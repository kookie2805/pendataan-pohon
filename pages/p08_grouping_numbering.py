"""Halaman 8: Pengelompokan Lokasi (Hierarki + Arah Survei + Bulk Edit) & Penomoran Pohon."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from config.settings import SISI_TROTOAR_OPTIONS
from database.db import get_session
from database.models import Location, NumberingHistory, Photo, TreeIndividual
from modules.numbering import (
    apply_numbering_plan,
    preview_auto_numbering,
    preview_fix_double_numbers,
    undo_last_numbering,
)
from utils.helpers import make_location_code


def render(project_id: int) -> None:
    st.markdown("## Pengelompokan Lokasi & Penomoran Pohon")
    st.caption(
        "Hierarki: Kota → Kecamatan → Kelurahan → Ruas Jalan → Segmen Survei → Sisi Trotoar → Individu Pohon. "
        "Atur arah survei agar definisi kanan/kiri konsisten, lakukan bulk edit, penomoran otomatis, koreksi nomor ganda, dan Undo."
    )

    tab_loc, tab_bulk, tab_num, tab_fix, tab_hist = st.tabs(
        [
            "📍 Struktur Lokasi & Arah Survei",
            "🛠️ Bulk Edit Lokasi / Sisi",
            "🔢 Penomoran Otomatis",
            "🩹 Koreksi Nomor Ganda (78a/78b)",
            "↩️ Riwayat & Undo",
        ]
    )

    # -------------------------------------------------------------------------
    # TAB 1: HIERARKI LOKASI & ARAH AWAL/AKHIR SURVEI
    # -------------------------------------------------------------------------
    with tab_loc:
        with st.expander("➕ Tambah / Tetapkan Ruas Jalan & Arah Survei", expanded=False):
            with st.form("form_add_loc", clear_on_submit=True):
                c1, c2, c3 = st.columns(3)
                kota = c1.text_input("Kota", value="Kota Semarang")
                kec = c2.text_input("Kecamatan", placeholder="Contoh: Banyumanik / Semarang Tengah")
                kel = c3.text_input("Kelurahan", placeholder="Contoh: Srondol Wetan / Sekayu")

                c4, c5, c6 = st.columns(3)
                jalan = c4.text_input("Nama Ruas Jalan / Lokasi*", placeholder="Contoh: Jl. Pandanaran")
                segmen = c5.text_input("Segmen Survei", placeholder="Contoh: Segmen 1 (Tugu Muda - Simpang Lima)")
                sisi = c6.selectbox("Sisi Lokasi", options=SISI_TROTOAR_OPTIONS)

                c7, c8 = st.columns(2)
                arah_awal = c7.text_input("Titik Arah Awal Survei*", placeholder="Contoh: Tugu Muda (Barat)")
                arah_akhir = c8.text_input("Titik Arah Akhir Survei*", placeholder="Contoh: Simpang Lima (Timur)")
                cat = st.text_input("Catatan Lokasi")

                if st.form_submit_button("Simpan Lokasi", type="primary"):
                    if not jalan.strip():
                        st.error("Nama ruas jalan wajib diisi.")
                    else:
                        with get_session() as session:
                            session.add(
                                Location(
                                    project_id=project_id,
                                    kota=kota.strip() or "Kota Semarang",
                                    kecamatan=kec.strip(),
                                    kelurahan=kel.strip(),
                                    nama_jalan=jalan.strip(),
                                    kode_lokasi=make_location_code(jalan.strip()),
                                    segmen=segmen.strip(),
                                    sisi_trotoar=sisi,
                                    arah_awal=arah_awal.strip(),
                                    arah_akhir=arah_akhir.strip(),
                                    catatan=cat.strip(),
                                )
                            )
                        st.success(f"Lokasi '{jalan.strip()}' berhasil disimpan.")
                        st.rerun()

        with get_session() as session:
            locs = session.query(Location).filter(Location.project_id == project_id).order_by(Location.nama_jalan.asc()).all()
        if locs:
            df_l = pd.DataFrame(
                [
                    {
                        "Kode": l.kode_lokasi,
                        "Kota": l.kota,
                        "Kecamatan": l.kecamatan,
                        "Kelurahan": l.kelurahan,
                        "Ruas Jalan / Lokasi": l.nama_jalan,
                        "Segmen": l.segmen,
                        "Sisi": l.sisi_trotoar,
                        "Arah Awal": l.arah_awal,
                        "Arah Akhir": l.arah_akhir,
                    }
                    for l in locs
                ]
            )
            st.dataframe(df_l, use_container_width=True, hide_index=True)
        else:
            st.info("Belum ada data lokasi terdaftar.")

    # -------------------------------------------------------------------------
    # TAB 2: BULK EDIT LOKASI & SISI TROTOAR
    # -------------------------------------------------------------------------
    with tab_bulk:
        st.subheader("Bulk Edit Ruas Jalan, Kecamatan, Kelurahan & Sisi Trotoar")
        st.caption("Tetapkan ratusan foto/pohon sekaligus ke ruas jalan dan sisi trotoar yang konsisten.")
        with get_session() as session:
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

        b1, b2 = st.columns(2)
        filter_by = b1.radio("Pilih target berdasarkan:", ["Subfolder Foto", "Nama Jalan Saat Ini"], horizontal=True)
        if filter_by == "Subfolder Foto":
            target_val = b2.selectbox("Pilih Subfolder", options=["(Pilih)"] + folders)
        else:
            target_val = b2.selectbox("Pilih Nama Jalan", options=["(Pilih)"] + streets)

        e1, e2, e3 = st.columns(3)
        new_kec = e1.text_input("Set Kecamatan (kosongkan jika tidak diubah)")
        new_kel = e2.text_input("Set Kelurahan (kosongkan jika tidak diubah)")
        new_jalan = e3.text_input("Set Nama Jalan Baru (kosongkan jika tidak diubah)")
        e4, e5 = st.columns(2)
        new_seg = e4.text_input("Set Segmen Survei (kosongkan jika tidak diubah)")
        new_sisi = e5.selectbox("Set Sisi Trotoar", options=["(Tidak diubah)"] + SISI_TROTOAR_OPTIONS)

        confirm_be = st.checkbox("Konfirmasi perubahan massal untuk seluruh pohon pada target terpilih.")
        if st.button("💾 Terapkan Bulk Edit", type="primary", disabled=(target_val == "(Pilih)" or not confirm_be)):
            with get_session() as session:
                if filter_by == "Subfolder Foto":
                    t_ids = [
                        r[0]
                        for r in session.query(Photo.tree_id)
                        .filter(
                            Photo.project_id == project_id,
                            Photo.relative_folder == target_val,
                            Photo.tree_id.isnot(None),
                        )
                        .distinct()
                        .all()
                    ]
                    trees = session.query(TreeIndividual).filter(TreeIndividual.id.in_(t_ids)).all()
                else:
                    trees = (
                        session.query(TreeIndividual)
                        .filter(TreeIndividual.project_id == project_id, TreeIndividual.nama_jalan == target_val)
                        .all()
                    )

                for t in trees:
                    if new_kec.strip():
                        t.kecamatan = new_kec.strip()
                    if new_kel.strip():
                        t.kelurahan = new_kel.strip()
                    if new_jalan.strip():
                        t.nama_jalan = new_jalan.strip()
                    if new_seg.strip():
                        t.segmen = new_seg.strip()
                    if new_sisi != "(Tidak diubah)":
                        t.sisi_trotoar = new_sisi
            st.success(f"Bulk edit berhasil diterapkan ke **{len(trees)} individu pohon**.")
            st.rerun()

    # -------------------------------------------------------------------------
    # TAB 3: PENOMORAN OTOMATIS + PREVIEW
    # -------------------------------------------------------------------------
    with tab_num:
        st.subheader("Penomoran Otomatis dengan Preview")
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

        n1, n2, n3, n4 = st.columns(4)
        mode = n1.selectbox(
            "Mode Penomoran",
            options=["per_side", "per_street", "location_code", "continuous"],
            format_func=lambda m: {
                "per_side": "Per Sisi Trotoar (SMG-PND-KN-001)",
                "per_street": "Per Ruas Jalan (SMG-PND-001)",
                "location_code": "Berdasarkan Kode Lokasi",
                "continuous": "Berkelanjutan Seluruh Lokasi (SMG-0001)",
            }[m],
        )
        prefix = n2.text_input("Kode Kota / Prefix", value="SMG")
        jl_f = n3.selectbox("Filter Ruas Jalan", options=["Semua"] + streets, key="num_jl")
        start_no = n4.number_input("Mulai dari Nomor", min_value=1, value=1)

        with get_session() as session:
            plan = preview_auto_numbering(
                session=session,
                project_id=project_id,
                mode=mode,
                city_prefix=prefix.strip().upper() or "SMG",
                nama_jalan_filter=jl_f,
                start_number=int(start_no),
            )

        st.caption(f"Preview penomoran untuk **{len(plan)} individu pohon** (belum disimpan ke database):")
        if plan:
            df_plan = pd.DataFrame(plan)[
                [
                    "nama_jalan",
                    "sisi_trotoar",
                    "old_nomor_pohon",
                    "new_nomor_pohon",
                    "old_kode_pohon",
                    "new_kode_pohon",
                    "file_name",
                ]
            ]
            df_plan.columns = [
                "Ruas Jalan",
                "Sisi",
                "No. Lama",
                "No. Baru",
                "Kode Lama",
                "Kode Baru",
                "Foto Primer",
            ]
            st.dataframe(df_plan.head(200), use_container_width=True, hide_index=True)

            conf_num = st.checkbox("Saya telah memeriksa preview penomoran dan siap menerapkannya.")
            if st.button("✅ Terapkan Penomoran Sekarang", type="primary", disabled=not conf_num):
                with get_session() as session:
                    apply_numbering_plan(session, project_id, plan, reason=f"Penomoran otomatis ({mode})")
                st.success(f"Penomoran berhasil diterapkan pada {len(plan)} pohon. Riwayat disimpan untuk Undo.")
                st.rerun()

    # -------------------------------------------------------------------------
    # TAB 4: KOREKSI NOMOR GANDA (78a / 78b)
    # -------------------------------------------------------------------------
    with tab_fix:
        st.subheader("Perbaikan Nomor Ganda (Contoh: 78a & 78b → 78, 79 & Geser Nomor Berikutnya)")
        with get_session() as session:
            fix_plan = preview_fix_double_numbers(session, project_id)

        if not fix_plan:
            st.info("Tidak ditemukan penomoran ganda (seperti 78a/78b atau duplikat nomor) saat ini.")
        else:
            st.warning(f"Ditemukan **{len(fix_plan)} pohon** yang akan dirapikan nomornya:")
            st.dataframe(pd.DataFrame(fix_plan), use_container_width=True, hide_index=True)
            conf_fix = st.checkbox("Konfirmasi perbaikan nomor ganda dan penggeseran nomor otomatis.")
            if st.button("🩹 Terapkan Perbaikan Nomor Ganda", type="primary", disabled=not conf_fix):
                with get_session() as session:
                    apply_numbering_plan(session, project_id, fix_plan, reason="Koreksi nomor ganda (78a/78b)")
                st.success("Nomor ganda berhasil dirapikan!")
                st.rerun()

    # -------------------------------------------------------------------------
    # TAB 5: RIWAYAT & UNDO
    # -------------------------------------------------------------------------
    with tab_hist:
        st.subheader("Riwayat Perubahan Penomoran & Undo")
        if st.button("↩️ Undo Penomoran Terakhir", type="secondary"):
            with get_session() as session:
                res = undo_last_numbering(session, project_id)
            if res["ok"]:
                st.success(res["message"])
                st.rerun()
            else:
                st.info(res["message"])

        with get_session() as session:
            hist = (
                session.query(NumberingHistory)
                .filter(NumberingHistory.project_id == project_id)
                .order_by(NumberingHistory.created_at.desc())
                .limit(200)
                .all()
            )
        if hist:
            df_h = pd.DataFrame(
                [
                    {
                        "Batch": h.batch_uid[:8],
                        "ID Pohon": h.tree_id[:8],
                        "No. Lama": h.old_nomor_pohon,
                        "No. Baru": h.new_nomor_pohon,
                        "Kode Lama": h.old_kode_pohon,
                        "Kode Baru": h.new_kode_pohon,
                        "Alasan": h.reason,
                        "Waktu": h.created_at.strftime("%Y-%m-%d %H:%M:%S") if h.created_at else "",
                    }
                    for h in hist
                ]
            )
            st.dataframe(df_h, use_container_width=True, hide_index=True)
        else:
            st.caption("Belum ada riwayat perubahan penomoran.")
