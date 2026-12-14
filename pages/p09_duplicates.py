"""Halaman 9: Duplicate Review (Konfirmasi manual kandidat duplikasi & multi-foto 1 pohon)."""
from __future__ import annotations

from pathlib import Path

import streamlit as st

from database.db import get_session
from database.models import DuplicateCandidate, Photo
from modules.duplicate_detector import merge_photos_to_tree, scan_duplicate_candidates


def render(project_id: int) -> None:
    st.markdown("## Duplicate Review (Pemeriksaan Kandidat Duplikasi)")
    st.caption(
        "Sistem tidak pernah menghapus atau menggabungkan pohon secara otomatis. "
        "Tinjau kandidat duplikasi berdasarkan hash file, perceptual hash, koordinat, waktu, dan nomor watermark."
    )

    c1, c2, c3, c4 = st.columns(4)
    max_phash = c1.slider("Maks. Jarak pHash", 2, 20, 10)
    max_dist = c2.number_input("Maks. Jarak Koordinat (m)", 1.0, 25.0, 4.0)
    max_time = c3.number_input("Maks. Selisih Waktu (detik)", 5.0, 120.0, 25.0)
    with c4:
        st.write("")
        st.write("")
        if st.button("🔍 Pindai Kandidat Duplikasi", type="primary", use_container_width=True):
            with st.spinner("Memindai kandidat duplikasi foto..."):
                with get_session() as session:
                    res = scan_duplicate_candidates(
                        session=session,
                        project_id=project_id,
                        max_phash_dist=max_phash,
                        max_coord_dist_m=float(max_dist),
                        max_time_diff_sec=float(max_time),
                    )
            st.success(
                f"Pemindaian selesai! Identik: {res['identik']}, "
                f"Satu individu: {res['satu_individu']}, Kandidat duplikat: {res['kandidat_duplikat']}."
            )
            st.rerun()

    st.divider()
    with get_session() as session:
        pending = (
            session.query(DuplicateCandidate)
            .filter(
                DuplicateCandidate.project_id == project_id,
                DuplicateCandidate.status == "Belum diperiksa",
            )
            .order_by(DuplicateCandidate.same_sha256.desc(), DuplicateCandidate.id.asc())
            .limit(30)
            .all()
        )
        total_pending = (
            session.query(DuplicateCandidate)
            .filter(
                DuplicateCandidate.project_id == project_id,
                DuplicateCandidate.status == "Belum diperiksa",
            )
            .count()
        )
        photo_ids = set()
        for c in pending:
            photo_ids.add(c.photo_id_a)
            photo_ids.add(c.photo_id_b)
        photo_map = {
            p.id: p
            for p in session.query(Photo).filter(Photo.id.in_(list(photo_ids))).all()
        } if photo_ids else {}

    st.caption(f"Menampilkan {len(pending)} dari {total_pending} kandidat yang belum diperiksa.")
    if not pending:
        st.info("Tidak ada kandidat duplikasi yang perlu diperiksa.")
        return

    for cand in pending:
        pa = photo_map.get(cand.photo_id_a)
        pb = photo_map.get(cand.photo_id_b)
        if not pa or not pb:
            continue

        with st.container(border=True):
            st.markdown(
                f"**Kategori:** `{cand.category}` | **Alasan:** {cand.notes} "
                f"| pHash dist: `{cand.phash_distance}` | Jarak: `{cand.coord_distance_m} m` | Waktu: `{cand.time_diff_sec} dtk`"
            )
            col_a, col_b = st.columns(2)
            with col_a:
                img_a = pa.thumbnail_path if pa.thumbnail_path and Path(pa.thumbnail_path).exists() else pa.original_path
                if img_a and Path(img_a).exists():
                    st.image(img_a, caption=f"Foto A: {pa.file_name}", use_container_width=True)
                st.caption(f"Folder: {pa.relative_folder} | EXIF: {pa.exif_lat}, {pa.exif_lon}")
            with col_b:
                img_b = pb.thumbnail_path if pb.thumbnail_path and Path(pb.thumbnail_path).exists() else pb.original_path
                if img_b and Path(img_b).exists():
                    st.image(img_b, caption=f"Foto B: {pb.file_name}", use_container_width=True)
                st.caption(f"Folder: {pb.relative_folder} | EXIF: {pb.exif_lat}, {pb.exif_lon}")

            b1, b2, b3 = st.columns(3)
            if b1.button("🔗 Gabungkan ke 1 Individu Pohon", key=f"dup_merge_{cand.id}", type="primary", use_container_width=True):
                with get_session() as session:
                    if pa.tree_id:
                        merge_photos_to_tree(session, pa.tree_id, [pb.id])
                    dc = session.query(DuplicateCandidate).filter(DuplicateCandidate.id == cand.id).first()
                    if dc:
                        dc.status = "Digabungkan ke satu pohon"
                st.success("Foto B berhasil digabungkan ke individu pohon Foto A.")
                st.rerun()

            if b2.button("🌳 Konfirmasi Pohon Berbeda", key=f"dup_diff_{cand.id}", use_container_width=True):
                with get_session() as session:
                    dc = session.query(DuplicateCandidate).filter(DuplicateCandidate.id == cand.id).first()
                    if dc:
                        dc.status = "Dikonfirmasi berbeda"
                st.rerun()

            if b3.button("Abaikan", key=f"dup_ign_{cand.id}", use_container_width=True):
                with get_session() as session:
                    dc = session.query(DuplicateCandidate).filter(DuplicateCandidate.id == cand.id).first()
                    if dc:
                        dc.status = "Diabaikan"
                st.rerun()
