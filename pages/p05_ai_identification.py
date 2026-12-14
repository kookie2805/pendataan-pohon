"""Halaman 5: AI Identification & Massive Batch Processing dengan Checkpoint/Resume."""
from __future__ import annotations

import json
import threading

import pandas as pd
import streamlit as st

from config.settings import get_bool_setting, get_int_setting, get_setting
from database.db import get_session
from database.models import BatchJob, Photo, TreeIndividual
from modules.batch_processor import (
    estimate_batch_cost,
    run_batch_identification,
    select_target_tree_ids,
)


def render(project_id: int) -> None:
    st.markdown("## AI Tree Identification (Batch Processing)")
    st.caption(
        "Identifikasi spesies pohon secara massal menggunakan Pl@ntNet API (mesin utama) "
        "dan Gemini Vision API (opsional) dengan caching, rate limiting, checkpoint, dan resume."
    )

    offline = get_bool_setting("OFFLINE_MODE", False)
    pn_key = get_setting("PLANTNET_API_KEY", "").strip()
    gem_key = get_setting("GEMINI_API_KEY", "").strip()

    if offline:
        st.warning(
            "Mode Offline sedang aktif. Identifikasi AI online dinonaktifkan. "
            "Ubah di menu **Settings** jika ingin menjalankan identifikasi online."
        )
    elif not pn_key and not gem_key:
        st.warning(
            "API key Pl@ntNet maupun Gemini belum dikonfigurasi. Silakan masukkan minimal salah satu API key "
            "di menu **Settings** sebelum menjalankan identifikasi online."
        )

    # Ringkasan status saat ini
    with get_session() as session:
        total_photos = session.query(Photo).filter(Photo.project_id == project_id).count()
        trees = session.query(TreeIndividual).filter(TreeIndividual.project_id == project_id).all()
        total_trees = len(trees)
        done_trees = sum(
            1
            for t in trees
            if t.status_validasi in ("Identifikasi AI selesai", "Perlu validasi", "Tervalidasi", "Tidak teridentifikasi")
        )
        failed_trees = sum(1 for t in trees if t.status_validasi == "Gagal diproses")
        unprocessed_trees = sum(
            1 for t in trees if t.status_validasi in ("Belum diproses", "Sedang diproses", "Perlu identifikasi ulang")
        )

        streets = sorted({t.nama_jalan for t in trees if t.nama_jalan})
        folders = sorted(
            {
                r[0]
                for r in session.query(Photo.relative_folder)
                .filter(Photo.project_id == project_id)
                .distinct()
                .all()
                if r[0]
            }
        )
        paused_jobs = (
            session.query(BatchJob)
            .filter(BatchJob.project_id == project_id, BatchJob.status == "paused")
            .order_by(BatchJob.updated_at.desc())
            .all()
        )
        recent_jobs = (
            session.query(BatchJob)
            .filter(BatchJob.project_id == project_id)
            .order_by(BatchJob.started_at.desc())
            .limit(10)
            .all()
        )

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Total Foto", f"{total_photos:,}")
    c2.metric("Individu Pohon", f"{total_trees:,}")
    c3.metric("Selesai Diproses", f"{done_trees:,}")
    c4.metric("Gagal Diproses", f"{failed_trees:,}")
    c5.metric("Belum Diproses", f"{unprocessed_trees:,}")

    st.divider()

    # Konfigurasi target batch
    st.subheader("Konfigurasi Batch Processing")
    f1, f2, f3 = st.columns(3)
    target_mode = f1.selectbox(
        "Target Pemrosesan",
        options=["unprocessed", "all", "failed"],
        format_func=lambda x: {
            "unprocessed": "Hanya yang belum diproses / gagal",
            "all": "Seluruh individu pohon",
            "failed": "Ulangi yang gagal diproses",
        }[x],
    )
    street_filter = f2.selectbox("Filter Ruas Jalan / Lokasi", options=["Semua"] + streets)
    folder_filter = f3.selectbox("Filter Subfolder", options=["Semua"] + folders)

    o1, o2, o3, o4 = st.columns(4)
    concurrency = o1.slider("Concurrency (Worker)", 1, 6, get_int_setting("BATCH_CONCURRENCY", 2))
    rpm = o2.number_input("Rate Limit (req/menit)", 5, 120, get_int_setting("PLANTNET_RATE_LIMIT_PER_MIN", 30))

    default_mode_idx = 2 if (gem_key and not pn_key) else 0
    ai_mode = o3.selectbox(
        "Mesin Identifikasi AI",
        options=["plantnet", "plantnet_gemini", "gemini_only"],
        index=default_mode_idx,
        format_func=lambda m: {
            "plantnet": "Pl@ntNet API (Utama)",
            "plantnet_gemini": "Pl@ntNet + Gemini Vision",
            "gemini_only": "Gemini Vision Saja (Tanpa Pl@ntNet)",
        }[m],
        help="Mode Gemini Saja memberikan identifikasi & analisis morfologi tanpa skor numerik Pl@ntNet.",
    )
    use_gemini = ai_mode in ("plantnet_gemini", "gemini_only")
    force_reid = o4.checkbox("Abaikan cache (identifikasi ulang)", value=False)

    if ai_mode == "gemini_only" and not gem_key:
        st.error("Mode **Gemini Vision Saja** memerlukan `GEMINI_API_KEY` di menu **Settings**.")
    elif ai_mode == "plantnet" and not pn_key:
        st.error("Mode **Pl@ntNet API** memerlukan `PLANTNET_API_KEY` di menu **Settings** (atau pilih *Gemini Vision Saja*).")
    elif ai_mode == "plantnet_gemini" and (not pn_key or not gem_key):
        st.error("Mode gabungan memerlukan `PLANTNET_API_KEY` dan `GEMINI_API_KEY` di menu **Settings**.")

    # Estimasi kebutuhan API sebelum mulai
    with get_session() as session:
        target_ids = select_target_tree_ids(
            session=session,
            project_id=project_id,
            mode=target_mode,
            nama_jalan=street_filter,
            relative_folder=folder_filter,
        )
        est = estimate_batch_cost(
            session=session,
            tree_ids=target_ids,
            use_gemini=use_gemini,
            force_reidentify=force_reid,
            rate_limit_per_min=int(rpm),
            ai_mode=ai_mode,
        )

    st.info(
        f"**Estimasi Sebelum Memulai:** {est['total_trees']:,} individu pohon ({est['total_photos']:,} foto) | "
        f"Tersedia di Cache: **{est['cached_trees']:,}** | "
        f"Perkiraan Request Pl@ntNet: **{est['plantnet_requests']:,}** | "
        f"Request Gemini: **{est['gemini_requests']:,}** | "
        f"Estimasi Waktu: **~{est['estimated_seconds'] / 60.0:.1f} menit**."
    )

    # Pemberitahuan privasi sebelum mengirim ke AI eksternal
    api_label = {
        "plantnet": "Pl@ntNet",
        "plantnet_gemini": "Pl@ntNet & Gemini Vision",
        "gemini_only": "Gemini Vision",
    }[ai_mode]
    privacy_ack = st.checkbox(
        f"Saya memahami bahwa salinan gambar (tanpa metadata EXIF GPS & dengan masking watermark bawah) "
        f"akan dikirim ke layanan AI eksternal ({api_label}). Foto asli dan koordinat tetap tersimpan lokal.",
        value=False,
    )

    # Kontrol Mulai / Jeda / Lanjutkan
    col_run, col_stop = st.columns([2, 1])
    if "batch_stop_event" not in st.session_state:
        st.session_state["batch_stop_event"] = threading.Event()

    has_required_keys = (
        (ai_mode == "gemini_only" and bool(gem_key))
        or (ai_mode == "plantnet" and bool(pn_key))
        or (ai_mode == "plantnet_gemini" and bool(pn_key) and bool(gem_key))
    )
    can_start = bool(target_ids) and privacy_ack and not offline and has_required_keys

    if col_stop.button("⏹️ Hentikan / Jeda Batch", use_container_width=True):
        st.session_state["batch_stop_event"].set()
        st.warning("Permintaan penghentian dikirim. Progres tersimpan otomatis sebagai checkpoint.")

    if col_run.button("🚀 Mulai Batch Identification", type="primary", disabled=not can_start, use_container_width=True):
        st.session_state["batch_stop_event"] = threading.Event()
        prog_bar = st.progress(0.0)
        stat_text = st.empty()

        def _on_progress(s: dict):
            pct = (s["processed"] / s["total"]) if s["total"] else 1.0
            prog_bar.progress(min(1.0, pct))
            stat_text.markdown(
                f"Progres: **{s['processed']}/{s['total']}** ({pct * 100:.1f}%) | "
                f"Sukses: **{s['success']}** (Cache: {s['cached']}) | Gagal: **{s['failed']}** | "
                f"API Req: **{s['api_requests']}** | "
                f"Waktu: **{s['elapsed_sec']}s** | Estimasi sisa: **{s['eta_sec']}s**"
                + (f" | Sisa kuota API: **{s['remaining_quota']}**" if s.get("remaining_quota") is not None else "")
            )

        res = run_batch_identification(
            project_id=project_id,
            tree_ids=target_ids,
            concurrency=concurrency,
            rate_limit_per_min=int(rpm),
            use_gemini=use_gemini,
            force_reidentify=force_reid,
            stop_event=st.session_state["batch_stop_event"],
            progress_callback=_on_progress,
            ai_mode=ai_mode,
        )
        if res["status"] == "completed":
            st.success(
                f"Batch selesai! Sukses: {res['success']}, Gagal: {res['failed']}, "
                f"Cache: {res['cached']}, Total Request API: {res['api_requests']}."
            )
        elif res["status"] == "paused":
            st.warning("Batch dijeda. Anda dapat melanjutkannya kapan saja melalui bagian Resume di bawah.")
        else:
            st.error(f"Batch berhenti karena error: {res.get('last_error')}")

    # Fitur Resume Batch yang Terhenti
    if paused_jobs:
        st.divider()
        st.subheader("⏯️ Lanjutkan Batch Terhenti (Resume Checkpoint)")
        for pj in paused_jobs:
            cfg = json.loads(pj.config_json or "{}")
            rem = cfg.get("remaining_tree_ids") or []
            st.write(
                f"Job `{pj.id[:8]}` — Selesai {pj.processed_items}/{pj.total_items}, tersisa **{len(rem)}** pohon."
            )
            if st.button(f"Lanjutkan Job {pj.id[:8]}", key=f"resume_{pj.id}", disabled=not (privacy_ack and has_required_keys and not offline)):
                st.session_state["batch_stop_event"] = threading.Event()
                prog_bar = st.progress(0.0)
                stat_text = st.empty()

                def _cb_res(s: dict):
                    pct = (s["processed"] / s["total"]) if s["total"] else 1.0
                    prog_bar.progress(min(1.0, pct))
                    stat_text.caption(f"Resume: {s['processed']}/{s['total']} | Sukses: {s['success']} | Gagal: {s['failed']}")

                run_batch_identification(
                    project_id=project_id,
                    tree_ids=rem,
                    concurrency=cfg.get("concurrency", 2),
                    rate_limit_per_min=cfg.get("rate_limit_per_min", 30),
                    use_gemini=cfg.get("use_gemini", False),
                    stop_event=st.session_state["batch_stop_event"],
                    progress_callback=_cb_res,
                    resume_job_id=pj.id,
                    ai_mode=cfg.get("ai_mode"),
                )
                st.rerun()

    # Riwayat Batch Job
    if recent_jobs:
        st.divider()
        st.subheader("Riwayat Batch Job")
        df_j = pd.DataFrame(
            [
                {
                    "Job ID": j.id[:8],
                    "Status": j.status,
                    "Total": j.total_items,
                    "Diproses": j.processed_items,
                    "Sukses": j.success_items,
                    "Cache": j.skipped_cached_items,
                    "Gagal": j.failed_items,
                    "API Req": j.api_requests_used,
                    "Error Terakhir": j.last_error[:80] if j.last_error else "",
                }
                for j in recent_jobs
            ]
        )
        st.dataframe(df_j, use_container_width=True, hide_index=True)
