"""Halaman 4: Ekstraksi Watermark Timemark / GPS Map Camera & Rekonsiliasi Metadata."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from database.db import get_session
from database.models import Photo, TreeIndividual
from modules.timemark_ocr import extract_and_save_timemark, get_ocr_engine_status


def render(project_id: int) -> None:
    st.markdown("## Ekstraksi Data Timemark & Metadata EXIF")
    st.caption(
        "Prioritas sumber data: (1) Excel Timemark -> (2) Metadata EXIF -> (3) Watermark OCR -> (4) Input Manual. "
        "Selisih koordinat antar sumber akan ditandai untuk validasi."
    )

    eng = get_ocr_engine_status()
    if eng["available"]:
        st.success(f"Engine OCR tersedia: **{eng['engine']}** (berjalan lokal / offline).")
    else:
        st.warning(
            "Engine OCR belum terpasang. Aplikasi tetap dapat membaca metadata EXIF dan impor Excel Timemark. "
            "Jalankan `pip install rapidocr-onnxruntime` untuk mengaktifkan OCR watermark."
        )

    with get_session() as session:
        total_photos = session.query(Photo).filter(Photo.project_id == project_id).count()
        ocr_done = (
            session.query(Photo)
            .filter(Photo.project_id == project_id, Photo.ocr_processed == True)  # noqa: E712
            .count()
        )
        conflicts = (
            session.query(TreeIndividual)
            .filter(
                TreeIndividual.project_id == project_id,
                TreeIndividual.konflik_metadata == True,  # noqa: E712
            )
            .count()
        )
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

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total Foto", f"{total_photos:,}")
    m2.metric("OCR Selesai", f"{ocr_done:,}")
    m3.metric("Belum OCR", f"{max(0, total_photos - ocr_done):,}")
    m4.metric("Konflik Metadata", f"{conflicts:,}")

    st.divider()
    c1, c2, c3 = st.columns(3)
    folder_sel = c1.selectbox("Filter Subfolder", options=["Semua"] + folders)
    only_unprocessed = c2.checkbox("Hanya foto yang belum diproses OCR", value=True)
    limit_n = c3.number_input("Batas jumlah foto per sesi (0 = semua)", min_value=0, value=50, step=10)

    if st.button("🔍 Mulai Ekstraksi Watermark OCR", type="primary", disabled=not eng["available"]):
        with get_session() as session:
            q = session.query(Photo).filter(Photo.project_id == project_id)
            if folder_sel != "Semua":
                q = q.filter(Photo.relative_folder == folder_sel)
            if only_unprocessed:
                q = q.filter(Photo.ocr_processed == False)  # noqa: E712
            if limit_n > 0:
                q = q.limit(int(limit_n))
            photo_ids = [p.id for p in q.all()]

        if not photo_ids:
            st.info("Tidak ada foto yang memenuhi kriteria OCR.")
        else:
            prog = st.progress(0.0)
            info = st.empty()
            ok_cnt = 0
            fail_cnt = 0
            for idx, pid in enumerate(photo_ids, start=1):
                with get_session() as session:
                    ph = session.query(Photo).filter(Photo.id == pid).first()
                    tr = (
                        session.query(TreeIndividual).filter(TreeIndividual.id == ph.tree_id).first()
                        if ph and ph.tree_id
                        else None
                    )
                    if ph:
                        res = extract_and_save_timemark(ph, tr)
                        if res.get("ok"):
                            ok_cnt += 1
                        else:
                            fail_cnt += 1
                prog.progress(idx / len(photo_ids))
                info.caption(f"Memproses OCR {idx}/{len(photo_ids)}...")
            st.success(f"Ekstraksi OCR selesai! Berhasil: {ok_cnt}, Gagal: {fail_cnt}.")
            st.rerun()

    st.subheader("Hasil Ekstraksi Metadata & Konflik")
    with get_session() as session:
        photos = (
            session.query(Photo)
            .filter(Photo.project_id == project_id)
            .order_by(Photo.ocr_processed.desc(), Photo.created_at.desc())
            .limit(200)
            .all()
        )
        rows = []
        for p in photos:
            t = p.tree
            rows.append(
                {
                    "Nama File": p.file_name,
                    "Sumber Koordinat": t.sumber_koordinat if t else "",
                    "EXIF Lat/Lon": f"{p.exif_lat}, {p.exif_lon}" if p.exif_lat is not None else "",
                    "OCR Lat/Lon": f"{p.ocr_lat}, {p.ocr_lon}" if p.ocr_lat is not None else "",
                    "OCR Tanggal": p.ocr_date,
                    "OCR Jam": p.ocr_time,
                    "OCR Alamat": p.ocr_address[:70],
                    "OCR No. Pohon": p.ocr_tree_number,
                    "Konflik": "Ya" if (t and t.konflik_metadata) else "Tidak",
                    "Catatan Konflik": t.catatan_konflik if t else "",
                }
            )
    if rows:
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
