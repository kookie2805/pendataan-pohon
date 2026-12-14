"""Halaman 7: Database Inventarisasi Pohon & Input Pengukuran Lapangan Manual."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from config.settings import KONDISI_POHON_OPTIONS, SISI_TROTOAR_OPTIONS, STATUS_VALIDASI_OPTIONS
from database.db import get_session
from database.models import Photo, TreeIndividual


def render(project_id: int) -> None:
    st.markdown("## Database Inventarisasi Pohon")
    st.caption(
        "Seluruh individu pohon terdaftar. Atribut pengukuran fisik (diameter batang, tinggi pohon, "
        "lebar tajuk, kondisi kesehatan) hanya diisi dari data pengukuran lapangan manual / impor."
    )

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

    c1, c2, c3 = st.columns(3)
    search_txt = c1.text_input("Cari pohon (kode / nama / jalan / surveyor)", "")
    f_street = c2.selectbox("Filter Ruas Jalan", options=["Semua"] + streets, key="db_street")
    f_status = c3.selectbox("Filter Status", options=["Semua"] + STATUS_VALIDASI_OPTIONS, key="db_status")

    with get_session() as session:
        q = session.query(TreeIndividual).filter(TreeIndividual.project_id == project_id)
        if f_street != "Semua":
            q = q.filter(TreeIndividual.nama_jalan == f_street)
        if f_status != "Semua":
            q = q.filter(TreeIndividual.status_validasi == f_status)
        if search_txt.strip():
            like = f"%{search_txt.strip()}%"
            q = q.filter(
                (TreeIndividual.kode_pohon.ilike(like))
                | (TreeIndividual.nomor_pohon.ilike(like))
                | (TreeIndividual.nama_lokal.ilike(like))
                | (TreeIndividual.nama_ilmiah.ilike(like))
                | (TreeIndividual.nama_jalan.ilike(like))
                | (TreeIndividual.nama_surveyor.ilike(like))
            )
        trees = q.order_by(TreeIndividual.nama_jalan.asc(), TreeIndividual.nomor_urut.asc(), TreeIndividual.created_at.asc()).all()
        photo_counts = {
            t.id: session.query(Photo).filter(Photo.tree_id == t.id).count()
            for t in trees[:500]
        }

    st.caption(f"Menampilkan {len(trees):,} individu pohon unik.")
    if not trees:
        st.info("Belum ada data pohon sesuai filter.")
        return

    df = pd.DataFrame(
        [
            {
                "ID": t.id[:8],
                "No. Pohon": t.nomor_pohon,
                "Kode Pohon": t.kode_pohon,
                "Kecamatan": t.kecamatan,
                "Kelurahan": t.kelurahan,
                "Nama Jalan": t.nama_jalan,
                "Segmen": t.segmen,
                "Sisi Trotoar": t.sisi_trotoar,
                "Nama Lokal": t.nama_lokal,
                "Nama Ilmiah": t.nama_ilmiah,
                "Genus": t.genus,
                "Famili": t.famili,
                "Latitude": t.latitude,
                "Longitude": t.longitude,
                "Sumber Koord": t.sumber_koordinat,
                "Tanggal": t.tanggal_survei,
                "Jam": t.jam_survei,
                "Skor AI (%)": t.skor_ai,
                "Kondisi": t.kondisi_pohon,
                "Diameter (cm)": t.diameter_batang,
                "Tinggi (m)": t.tinggi_pohon,
                "Lebar Tajuk (m)": t.lebar_tajuk,
                "Surveyor": t.nama_surveyor,
                "Jml Foto": photo_counts.get(t.id, 0),
                "Status Validasi": t.status_validasi,
                "Catatan": t.catatan,
            }
            for t in trees[:500]
        ]
    )
    st.dataframe(df, use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("Edit Detail & Input Pengukuran Lapangan Manual")
    selected_tree = st.selectbox(
        "Pilih individu pohon untuk diedit",
        options=trees[:300],
        format_func=lambda t: f"{t.kode_pohon or t.nomor_pohon or t.id[:8]} | {t.nama_jalan or '-'} | {t.nama_lokal or t.nama_ilmiah or 'Belum teridentifikasi'}",
    )

    with st.form("form_edit_tree"):
        e1, e2, e3 = st.columns(3)
        kec = e1.text_input("Kecamatan", value=selected_tree.kecamatan or "")
        kel = e2.text_input("Kelurahan", value=selected_tree.kelurahan or "")
        jl = e3.text_input("Nama Jalan", value=selected_tree.nama_jalan or "")

        e4, e5, e6 = st.columns(3)
        seg = e4.text_input("Segmen", value=selected_tree.segmen or "")
        sisi_idx = (
            SISI_TROTOAR_OPTIONS.index(selected_tree.sisi_trotoar) + 1
            if selected_tree.sisi_trotoar in SISI_TROTOAR_OPTIONS
            else 0
        )
        sisi = e5.selectbox("Sisi Trotoar", options=[""] + SISI_TROTOAR_OPTIONS, index=sisi_idx)
        surv = e6.text_input("Nama Surveyor", value=selected_tree.nama_surveyor or "")

        m1, m2, m3, m4 = st.columns(4)
        kond_idx = (
            KONDISI_POHON_OPTIONS.index(selected_tree.kondisi_pohon)
            if selected_tree.kondisi_pohon in KONDISI_POHON_OPTIONS
            else 0
        )
        kondisi = m1.selectbox("Kondisi Pohon", options=KONDISI_POHON_OPTIONS, index=kond_idx)
        diam = m2.text_input(
            "Diameter Batang (cm)",
            value="" if selected_tree.diameter_batang is None else str(selected_tree.diameter_batang),
        )
        tinggi = m3.text_input(
            "Tinggi Pohon (m)",
            value="" if selected_tree.tinggi_pohon is None else str(selected_tree.tinggi_pohon),
        )
        tajuk = m4.text_input(
            "Lebar Tajuk (m)",
            value="" if selected_tree.lebar_tajuk is None else str(selected_tree.lebar_tajuk),
        )

        k1, k2 = st.columns(2)
        lat_in = k1.text_input("Latitude (kosongkan jika tidak ada)", value="" if selected_tree.latitude is None else str(selected_tree.latitude))
        lon_in = k2.text_input("Longitude (kosongkan jika tidak ada)", value="" if selected_tree.longitude is None else str(selected_tree.longitude))
        note_in = st.text_area("Catatan Lapangan", value=selected_tree.catatan or "")

        if st.form_submit_button("💾 Simpan Perubahan", type="primary"):
            def _opt_float(v: str):
                s = v.strip().replace(",", ".")
                return float(s) if s else None

            try:
                new_lat = _opt_float(lat_in)
                new_lon = _opt_float(lon_in)
                new_d = _opt_float(diam)
                new_h = _opt_float(tinggi)
                new_c = _opt_float(tajuk)
            except ValueError:
                st.error("Pastikan nilai angka (diameter, tinggi, lebar tajuk, koordinat) valid.")
                return

            with get_session() as session:
                tr = session.query(TreeIndividual).filter(TreeIndividual.id == selected_tree.id).first()
                if tr:
                    tr.kecamatan = kec.strip()
                    tr.kelurahan = kel.strip()
                    tr.nama_jalan = jl.strip()
                    tr.segmen = seg.strip()
                    tr.sisi_trotoar = sisi
                    tr.nama_surveyor = surv.strip()
                    tr.kondisi_pohon = kondisi
                    tr.diameter_batang = new_d
                    tr.tinggi_pohon = new_h
                    tr.lebar_tajuk = new_c
                    if new_lat != tr.latitude or new_lon != tr.longitude:
                        tr.latitude = new_lat
                        tr.longitude = new_lon
                        tr.sumber_koordinat = "Manual" if new_lat is not None else ""
                    tr.catatan = note_in.strip()
            st.success("Perubahan individu pohon berhasil disimpan.")
            st.rerun()
