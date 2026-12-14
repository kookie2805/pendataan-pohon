"""Halaman 6: Validasi Identifikasi Pohon (side-by-side foto + watermark zoom + keyboard nav + bulk validation)."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from config.settings import STATUS_VALIDASI_OPTIONS
from database.db import get_session
from database.models import Photo, SpeciesReference, TreeIndividual
from modules.batch_processor import identify_single_tree
from modules.duplicate_detector import merge_photos_to_tree, split_photo_to_new_tree
from modules.image_processor import crop_watermark_preview
from modules.taxonomy import match_species_reference
from modules.validation import (
    apply_bulk_validation,
    preview_bulk_validation,
    select_alternative_candidate,
    validate_tree,
)


def _inject_keyboard_shortcuts() -> None:
    """Aktifkan navigasi keyboard: Panah Kanan (Berikutnya), Panah Kiri (Sebelumnya), Ctrl+Enter (Simpan & Lanjut)."""
    components.html(
        """
        <script>
        const doc = window.parent.document;
        if (!doc._treeValKeyBound) {
            doc._treeValKeyBound = true;
            doc.addEventListener('keydown', function(e) {
                const tag = (e.target && e.target.tagName) ? e.target.tagName.toLowerCase() : '';
                if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
                const btns = Array.from(doc.querySelectorAll('button'));
                if (e.key === 'ArrowRight') {
                    const b = btns.find(x => x.innerText.includes('Berikutnya'));
                    if (b) b.click();
                } else if (e.key === 'ArrowLeft') {
                    const b = btns.find(x => x.innerText.includes('Sebelumnya'));
                    if (b) b.click();
                } else if (e.key === 'Enter') {
                    const b = btns.find(x => x.innerText.includes('Simpan & Lanjutkan'));
                    if (b) b.click();
                }
            });
        }
        </script>
        """,
        height=0,
    )


def render(project_id: int) -> None:
    st.markdown("## Validasi Identifikasi Pohon")
    st.caption(
        "Periksa hasil identifikasi AI secara cepat berdampingan dengan foto asli dan zoom watermark. "
        "Pintasan keyboard (saat tidak mengetik): `←` Sebelumnya | `→` Berikutnya | `Enter` Simpan & Lanjutkan."
    )
    _inject_keyboard_shortcuts()

    tab_single, tab_bulk = st.tabs(["✅ Validasi Cepat per Pohon", "⚡ Bulk Validation"])

    with get_session() as session:
        streets = sorted(
            {
                r[0]
                for r in session.query(TreeIndividual.nama_jalan)
                .filter(TreeIndividual.project_id == project_id)
                .distinct()
                .all()
                if r[0]
            }
        )
        species_refs = session.query(SpeciesReference).order_by(SpeciesReference.nama_lokal.asc()).all()

    # -------------------------------------------------------------------------
    # TAB 1: VALIDASI SATU PER SATU
    # -------------------------------------------------------------------------
    with tab_single:
        f1, f2, f3, f4 = st.columns(4)
        search_q = f1.text_input("Cari (kode / spesies / jalan)", value="", key="val_search")
        status_f = f2.selectbox("Filter Status", options=["Semua"] + STATUS_VALIDASI_OPTIONS, key="val_status")
        street_f = f3.selectbox("Filter Ruas Jalan", options=["Semua"] + streets, key="val_street")
        max_score_f = f4.slider("Maksimum Skor AI (%)", 0, 100, 100, key="val_max_score")

        with get_session() as session:
            q = session.query(TreeIndividual).filter(TreeIndividual.project_id == project_id)
            if status_f != "Semua":
                q = q.filter(TreeIndividual.status_validasi == status_f)
            if street_f != "Semua":
                q = q.filter(TreeIndividual.nama_jalan == street_f)
            if search_q.strip():
                like = f"%{search_q.strip()}%"
                q = q.filter(
                    (TreeIndividual.kode_pohon.ilike(like))
                    | (TreeIndividual.nomor_pohon.ilike(like))
                    | (TreeIndividual.nama_lokal.ilike(like))
                    | (TreeIndividual.nama_ilmiah.ilike(like))
                    | (TreeIndividual.nama_jalan.ilike(like))
                )
            trees = q.order_by(TreeIndividual.nama_jalan.asc(), TreeIndividual.nomor_urut.asc(), TreeIndividual.created_at.asc()).all()
            if max_score_f < 100:
                trees = [t for t in trees if t.skor_ai is None or t.skor_ai <= max_score_f]

        if not trees:
            st.info("Tidak ada individu pohon yang cocok dengan filter saat ini.")
        else:
            if "val_idx" not in st.session_state:
                st.session_state["val_idx"] = 0
            st.session_state["val_idx"] = max(0, min(st.session_state["val_idx"], len(trees) - 1))
            idx = st.session_state["val_idx"]
            tree = trees[idx]

            # Bar navigasi atas
            n1, n2, n3 = st.columns([1, 2, 1])
            if n1.button("⬅️ Sebelumnya", use_container_width=True, disabled=idx == 0):
                st.session_state["val_idx"] = max(0, idx - 1)
                st.rerun()
            n2.markdown(
                f"<div style='text-align:center;padding-top:6px;'><b>Pohon {idx + 1} dari {len(trees)}</b> "
                f"| Kode: <code>{tree.kode_pohon or tree.nomor_pohon or tree.id[:8]}</code> "
                f"| Status: <b>{tree.status_validasi}</b></div>",
                unsafe_allow_html=True,
            )
            if n3.button("Berikutnya ➡️", use_container_width=True, disabled=idx >= len(trees) - 1):
                st.session_state["val_idx"] = min(len(trees) - 1, idx + 1)
                st.rerun()

            if tree.konflik_identifikasi or tree.konflik_metadata:
                st.warning(f"Perhatian Konflik: {tree.catatan_konflik or 'Terdapat konflik identifikasi/metadata.'}")

            with get_session() as session:
                photos = session.query(Photo).filter(Photo.tree_id == tree.id).all()
                matched_ref = match_species_reference(
                    session, scientific_name=tree.nama_ilmiah, genus=tree.genus
                )

            col_img, col_info = st.columns([1.15, 1])
            with col_img:
                if photos:
                    ph_active = photos[0]
                    if len(photos) > 1:
                        ph_idx = st.selectbox(
                            f"Foto individu ini ({len(photos)} foto)",
                            options=list(range(len(photos))),
                            format_func=lambda i: f"Foto #{i + 1}: {photos[i].file_name}",
                        )
                        ph_active = photos[ph_idx]

                    p_path = Path(ph_active.original_path)
                    if p_path.exists():
                        st.image(str(p_path), caption=f"Foto Asli: {ph_active.file_name}", use_container_width=True)
                        with st.expander("🔎 Zoom Area Watermark Timemark", expanded=True):
                            wm_crop = crop_watermark_preview(p_path, bottom_ratio=0.28)
                            if wm_crop is not None:
                                st.image(wm_crop, use_container_width=True)
                    else:
                        st.error(f"File foto tidak ditemukan di disk: {p_path}")

                    # Tombol gabungkan / pisahkan foto
                    with st.expander("🔗 Kelola Pengelompokan Foto Individu"):
                        if len(photos) > 1:
                            if st.button("✂️ Pisahkan Foto Aktif Menjadi Pohon Baru", key=f"split_{ph_active.id}"):
                                with get_session() as session:
                                    res = split_photo_to_new_tree(session, ph_active.id)
                                if res["ok"]:
                                    st.success("Foto berhasil dipisahkan menjadi individu pohon baru.")
                                    st.rerun()
                                else:
                                    st.warning(res["message"])

                        other_trees = [t for t in trees if t.id != tree.id][:50]
                        if other_trees:
                            target_merge = st.selectbox(
                                "Gabungkan foto pohon ini ke individu pohon lain:",
                                options=other_trees,
                                format_func=lambda t: f"{t.kode_pohon or t.nomor_pohon or t.id[:8]} — {t.nama_jalan} ({t.nama_lokal or 'Belum teridentifikasi'})",
                                key=f"merge_sel_{tree.id}",
                            )
                            if st.button("🔗 Gabungkan Foto ke Pohon Terpilih", key=f"merge_btn_{tree.id}"):
                                with get_session() as session:
                                    res = merge_photos_to_tree(
                                        session, target_merge.id, [p.id for p in photos]
                                    )
                                if res["ok"]:
                                    st.success("Foto berhasil digabungkan ke satu individu pohon.")
                                    st.rerun()
                else:
                    st.warning("Individu pohon ini tidak memiliki foto terlampir.")

            with col_info:
                st.markdown(f"**Lokasi:** {tree.nama_jalan or '-'} | **Sisi:** {tree.sisi_trotoar or '-'}")
                st.markdown(
                    f"**Nomor Pohon:** `{tree.nomor_pohon or '-'}` | "
                    f"**Koordinat:** `{tree.latitude}, {tree.longitude}` ({tree.sumber_koordinat or '-'})"
                )
                score_txt = f"{tree.skor_ai:.2f}%" if tree.skor_ai is not None else "Tidak tersedia"
                st.markdown(
                    f"**Hasil AI:** **{tree.nama_lokal or '-'}** (*{tree.nama_ilmiah or '-'}*)  \n"
                    f"**Skor Asli API:** `{score_txt}` ({tree.tingkat_keyakinan}) | **Sumber:** {tree.sumber_identifikasi or '-'}"
                )
                if tree.karakteristik_visual:
                    st.caption(f"Karakteristik Morfologi: {tree.karakteristik_visual}")
                if matched_ref:
                    st.success(
                        f"**Referensi Semarang:** {matched_ref.nama_lokal} (*{matched_ref.nama_ilmiah}*, {matched_ref.famili}) — {matched_ref.karakteristik}"
                    )

                # Kandidat alternatif AI
                cands = json.loads(tree.kandidat_alternatif_json or "[]")
                if cands:
                    st.markdown("**Kandidat Spesies AI:**")
                    for ci, c in enumerate(cands[:3]):
                        sc = f"{c.get('score')}%" if c.get("score") is not None else "N/A"
                        cc1, cc2 = st.columns([3, 1])
                        cc1.write(
                            f"{ci + 1}. **{c.get('local_name') or '-'}** (*{c.get('scientific_name') or '-'}*) — Skor: `{sc}`"
                        )
                        if cc2.button("Pilih", key=f"pick_{tree.id}_{ci}", use_container_width=True):
                            with get_session() as session:
                                select_alternative_candidate(session, tree.id, ci)
                            st.session_state["val_idx"] = min(len(trees) - 1, idx + 1)
                            st.rerun()

                st.divider()
                # Form ubah jenis pohon
                ref_options = ["(Isi manual / pertahankan saat ini)"] + [
                    f"{r.nama_lokal} — {r.nama_ilmiah} ({r.famili})" for r in species_refs
                ]
                chosen_ref_str = st.selectbox("Pilih Cepat dari Referensi Pohon", options=ref_options, key=f"ref_pick_{tree.id}")
                init_loc = tree.nama_lokal or ""
                init_sci = tree.nama_ilmiah or ""
                init_gen = tree.genus or ""
                init_fam = tree.famili or ""
                if chosen_ref_str != ref_options[0]:
                    sel_r = species_refs[ref_options.index(chosen_ref_str) - 1]
                    init_loc = sel_r.nama_lokal
                    init_sci = sel_r.nama_ilmiah
                    init_gen = sel_r.genus
                    init_fam = sel_r.famili

                in_loc = st.text_input("Nama Lokal", value=init_loc, key=f"in_loc_{tree.id}")
                in_sci = st.text_input("Nama Ilmiah", value=init_sci, key=f"in_sci_{tree.id}")
                g1, g2 = st.columns(2)
                in_gen = g1.text_input("Genus", value=init_gen, key=f"in_gen_{tree.id}")
                in_fam = g2.text_input("Famili", value=init_fam, key=f"in_fam_{tree.id}")
                in_note = st.text_input("Catatan Validasi (opsional)", value="", key=f"in_note_{tree.id}")

                # Tombol aksi validasi
                b1, b2 = st.columns(2)
                if b1.button("✅ Terima & Simpan & Lanjutkan", type="primary", use_container_width=True):
                    with get_session() as session:
                        validate_tree(
                            session=session,
                            tree_id=tree.id,
                            action="Validasi / Terima",
                            new_local=in_loc,
                            new_scientific=in_sci,
                            new_genus=in_gen,
                            new_family=in_fam,
                            new_status="Tervalidasi",
                            notes=in_note,
                        )
                    st.session_state["val_idx"] = min(len(trees) - 1, idx + 1)
                    st.rerun()

                if b2.button("❓ Tandai Tidak Diketahui", use_container_width=True):
                    with get_session() as session:
                        validate_tree(
                            session=session,
                            tree_id=tree.id,
                            action="Tandai Tidak Diketahui",
                            new_status="Tidak teridentifikasi",
                            notes=in_note,
                        )
                    st.session_state["val_idx"] = min(len(trees) - 1, idx + 1)
                    st.rerun()

                if st.button("🔄 Identifikasi Ulang Pohon Ini (AI)", use_container_width=True):
                    from config.settings import get_setting

                    pn_k = get_setting("PLANTNET_API_KEY", "").strip()
                    gem_k = get_setting("GEMINI_API_KEY", "").strip()
                    re_mode = "gemini_only" if (not pn_k and gem_k) else "plantnet"
                    with st.spinner("Mengidentifikasi ulang..."):
                        res = identify_single_tree(tree.id, force_reidentify=True, ai_mode=re_mode)
                    if res["status"] in ("success", "cached"):
                        st.success("Identifikasi ulang selesai.")
                        st.rerun()
                    else:
                        st.error(res.get("error", "Gagal identifikasi ulang."))

    # -------------------------------------------------------------------------
    # TAB 2: BULK VALIDATION DENGAN PREVIEW & KONFIRMASI
    # -------------------------------------------------------------------------
    with tab_bulk:
        st.subheader("Bulk Validation (dengan Preview & Konfirmasi)")
        st.caption(
            "Validasi massal untuk pohon dengan skor asli Pl@ntNet di atas ambang tertentu dan tanpa konflik."
        )
        bk1, bk2, bk3 = st.columns(3)
        min_sc = bk1.slider("Minimum Skor Asli Pl@ntNet (%)", 60, 100, 85)
        bk_street = bk2.selectbox("Ruas Jalan", options=["Semua"] + streets, key="bk_street")
        excl_conf = bk3.checkbox("Kecualikan yang memiliki konflik", value=True)

        with get_session() as session:
            candidates = preview_bulk_validation(
                session=session,
                project_id=project_id,
                min_score=float(min_sc),
                nama_jalan=bk_street,
                exclude_conflicts=excl_conf,
            )

        st.write(f"Ditemukan **{len(candidates)} individu pohon** yang memenuhi syarat:")
        if candidates:
            df_bk = pd.DataFrame(
                [
                    {
                        "Kode Pohon": t.kode_pohon,
                        "Nama Jalan": t.nama_jalan,
                        "Nama Lokal": t.nama_lokal,
                        "Nama Ilmiah": t.nama_ilmiah,
                        "Skor AI (%)": t.skor_ai,
                        "Status Saat Ini": t.status_validasi,
                    }
                    for t in candidates
                ]
            )
            st.dataframe(df_bk, use_container_width=True, hide_index=True)

            confirm_bk = st.checkbox(
                f"Saya telah memeriksa daftar di atas dan menyetujui validasi massal untuk {len(candidates)} pohon."
            )
            if st.button("✅ Terapkan Bulk Validation", type="primary", disabled=not confirm_bk):
                with get_session() as session:
                    cnt = apply_bulk_validation(session, [t.id for t in candidates])
                st.success(f"Berhasil memvalidasi {cnt} individu pohon.")
                st.rerun()
