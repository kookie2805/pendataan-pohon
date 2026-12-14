"""Halaman 2: Manajemen Proyek Survei."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from database.db import get_session
from database.models import Location, Photo, Project, TreeIndividual


def render(project_id: int) -> None:
    st.markdown("## Manajemen Proyek Survei")
    st.caption("Kelola proyek inventarisasi pohon untuk beberapa kawasan atau periode survei.")

    with st.expander("➕ Buat Proyek Survei Baru", expanded=False):
        with st.form("form_new_project", clear_on_submit=True):
            p_name = st.text_input("Nama Proyek*", placeholder="Contoh: Survei Pohon Koridor Pandanaran 2026")
            p_city = st.text_input("Kota / Wilayah", value="Kota Semarang")
            p_date = st.text_input("Tanggal / Periode Survei", placeholder="Contoh: Desember 2026")
            p_desc = st.text_area("Deskripsi Proyek")
            submitted = st.form_submit_button("Simpan Proyek", type="primary")
            if submitted:
                if not p_name.strip():
                    st.error("Nama proyek wajib diisi.")
                else:
                    try:
                        with get_session() as session:
                            proj = Project(
                                name=p_name.strip(),
                                city=p_city.strip() or "Kota Semarang",
                                survey_date=p_date.strip(),
                                description=p_desc.strip(),
                            )
                            session.add(proj)
                        st.success(f"Proyek '{p_name.strip()}' berhasil dibuat.")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Gagal membuat proyek (pastikan nama unik): {exc}")

    with get_session() as session:
        projects = session.query(Project).order_by(Project.created_at.desc()).all()
        rows = []
        for p in projects:
            t_cnt = session.query(TreeIndividual).filter(TreeIndividual.project_id == p.id).count()
            ph_cnt = session.query(Photo).filter(Photo.project_id == p.id).count()
            loc_cnt = session.query(Location).filter(Location.project_id == p.id).count()
            rows.append(
                {
                    "ID": p.id,
                    "Nama Proyek": p.name,
                    "Kota": p.city,
                    "Periode": p.survey_date,
                    "Lokasi": loc_cnt,
                    "Individu Pohon": t_cnt,
                    "Total Foto": ph_cnt,
                    "Deskripsi": p.description,
                }
            )

    if rows:
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("Hapus Proyek (dengan Konfirmasi)")
    with get_session() as session:
        all_p = session.query(Project).order_by(Project.id.asc()).all()
    if len(all_p) <= 1:
        st.caption("Minimal harus terdapat satu proyek aktif.")
    else:
        del_proj = st.selectbox(
            "Pilih proyek yang ingin dihapus",
            options=all_p,
            format_func=lambda x: f"[{x.id}] {x.name}",
            key="del_proj_select",
        )
        confirm = st.checkbox(
            f"Saya yakin ingin menghapus proyek '{del_proj.name}' beserta seluruh catatan datanya (foto asli di disk TIDAK akan dihapus).",
            key="confirm_del_proj",
        )
        if st.button("Hapus Proyek Terpilih", type="secondary", disabled=not confirm):
            with get_session() as session:
                obj = session.query(Project).filter(Project.id == del_proj.id).first()
                if obj:
                    session.delete(obj)
            st.success("Proyek berhasil dihapus dari database.")
            st.rerun()
