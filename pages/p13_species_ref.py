"""Halaman 13: Database Referensi Jenis Pohon Perkotaan Semarang (CRUD Lengkap)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from database.db import get_session
from database.models import SpeciesReference
from modules.taxonomy import list_species_references


def render(project_id: int) -> None:
    st.markdown("## Referensi Jenis Pohon Perkotaan (Kota Semarang)")
    st.caption(
        "Database referensi awal nomenklatur pohon perkotaan Indonesia (diverifikasi terhadap POWO/GBIF/Catalogue of Life). "
        "Referensi ini membantu pencocokan nama lokal dan validasi tanpa membatasi hasil AI."
    )

    search = st.text_input("Cari nama lokal, nama ilmiah, sinonim, atau famili", "")
    with get_session() as session:
        refs = list_species_references(session, search=search)

    st.caption(f"Menampilkan {len(refs)} jenis pohon referensi.")
    if refs:
        df = pd.DataFrame(
            [
                {
                    "ID": r.id,
                    "Nama Lokal": r.nama_lokal,
                    "Nama Ilmiah": r.nama_ilmiah,
                    "Sinonim": r.sinonim,
                    "Genus": r.genus,
                    "Famili": r.famili,
                    "Karakteristik Morfologi": r.karakteristik,
                    "Sumber": r.sumber_taksonomi,
                }
                for r in refs
            ]
        )
        st.dataframe(df, use_container_width=True, hide_index=True)

    st.divider()
    col_add, col_edit = st.columns(2)

    with col_add:
        st.subheader("➕ Tambah Referensi Baru")
        with st.form("form_add_species", clear_on_submit=True):
            n_lok = st.text_input("Nama Lokal*")
            n_ilm = st.text_input("Nama Ilmiah*")
            n_sin = st.text_input("Sinonim (pisahkan dengan koma)")
            c1, c2 = st.columns(2)
            n_gen = c1.text_input("Genus")
            n_fam = c2.text_input("Famili")
            n_kar = st.text_area("Karakteristik Morfologi")
            n_src = st.text_input("Sumber Taksonomi", value="POWO / GBIF")
            if st.form_submit_button("Simpan Referensi", type="primary"):
                if not n_lok.strip() or not n_ilm.strip():
                    st.error("Nama lokal dan nama ilmiah wajib diisi.")
                else:
                    gen_val = n_gen.strip() or n_ilm.strip().split()[0]
                    with get_session() as session:
                        session.add(
                            SpeciesReference(
                                nama_lokal=n_lok.strip(),
                                nama_ilmiah=n_ilm.strip(),
                                sinonim=n_sin.strip(),
                                genus=gen_val,
                                famili=n_fam.strip(),
                                karakteristik=n_kar.strip(),
                                sumber_taksonomi=n_src.strip(),
                            )
                        )
                    st.success(f"Referensi '{n_lok.strip()}' berhasil ditambahkan.")
                    st.rerun()

    with col_edit:
        st.subheader("✏️ Ubah / Hapus Referensi")
        if refs:
            sel = st.selectbox(
                "Pilih spesies untuk diubah/dihapus",
                options=refs,
                format_func=lambda r: f"{r.nama_lokal} — {r.nama_ilmiah}",
            )
            with st.form("form_edit_species"):
                e_lok = st.text_input("Nama Lokal", value=sel.nama_lokal)
                e_ilm = st.text_input("Nama Ilmiah", value=sel.nama_ilmiah)
                e_sin = st.text_input("Sinonim", value=sel.sinonim or "")
                c1, c2 = st.columns(2)
                e_gen = c1.text_input("Genus", value=sel.genus or "")
                e_fam = c2.text_input("Famili", value=sel.famili or "")
                e_kar = st.text_area("Karakteristik Morfologi", value=sel.karakteristik or "")
                if st.form_submit_button("Simpan Perubahan", type="primary"):
                    with get_session() as session:
                        obj = session.query(SpeciesReference).filter(SpeciesReference.id == sel.id).first()
                        if obj:
                            obj.nama_lokal = e_lok.strip()
                            obj.nama_ilmiah = e_ilm.strip()
                            obj.sinonim = e_sin.strip()
                            obj.genus = e_gen.strip()
                            obj.famili = e_fam.strip()
                            obj.karakteristik = e_kar.strip()
                    st.success("Referensi berhasil diperbarui.")
                    st.rerun()

            confirm_del = st.checkbox(f"Konfirmasi hapus referensi '{sel.nama_lokal}'", key="del_sp_chk")
            if st.button("🗑️ Hapus Referensi Terpilih", disabled=not confirm_del):
                with get_session() as session:
                    obj = session.query(SpeciesReference).filter(SpeciesReference.id == sel.id).first()
                    if obj:
                        session.delete(obj)
                st.success("Referensi berhasil dihapus.")
                st.rerun()
