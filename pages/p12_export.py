"""Halaman 12: Export Data (Excel 8 Sheet, Pemetaan Template Excel Pengguna, dan Ekspor GIS)."""
from __future__ import annotations

import tempfile
from pathlib import Path

import openpyxl
import streamlit as st

from config.settings import STATUS_VALIDASI_OPTIONS
from database.db import get_session
from database.models import TreeIndividual
from modules.excel_export import export_inventory_excel, export_to_user_template
from modules.gis_export import export_spatial_data

TREE_FIELD_OPTIONS = [
    "(Kosongkan)",
    "nomor_pohon",
    "nomor_urut",
    "kode_pohon",
    "kecamatan",
    "kelurahan",
    "nama_jalan",
    "segmen",
    "sisi_trotoar",
    "nama_lokal",
    "nama_ilmiah",
    "genus",
    "famili",
    "latitude",
    "longitude",
    "sumber_koordinat",
    "tanggal_survei",
    "jam_survei",
    "skor_ai",
    "kondisi_pohon",
    "diameter_batang",
    "tinggi_pohon",
    "lebar_tajuk",
    "nama_surveyor",
    "status_validasi",
    "catatan",
]


def render(project_id: int) -> None:
    st.markdown("## Export Data Inventarisasi & Spasial GIS")
    st.caption(
        "Ekspor seluruh atau sebagian data inventarisasi ke Excel 8 sheet profesional, "
        "isi template Excel survei milik Anda, atau ekspor layer GIS EPSG:4326."
    )

    tab_xl, tab_tmpl, tab_gis = st.tabs(
        [
            "📗 Export Excel 8 Sheet",
            "📑 Isi Template Excel Pengguna",
            "🗺️ Export Spasial GIS (EPSG:4326)",
        ]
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

    # -------------------------------------------------------------------------
    # TAB 1: EXPORT EXCEL 8 SHEET
    # -------------------------------------------------------------------------
    with tab_xl:
        st.subheader("Workbook Excel Inventarisasi Pohon (8 Sheet Lengkap)")
        st.markdown(
            "Mencakup: **1. Inventarisasi Pohon**, **2. Rekapitulasi Jenis**, **3. Rekapitulasi Lokasi**, "
            "**4. Matriks Jenis per Lokasi**, **5. Data Perlu Validasi**, **6. Dokumentasi Foto**, "
            "**7. Urutan Pohon**, dan **8. Log Identifikasi**."
        )

        e1, e2, e3 = st.columns(3)
        f_jalan = e1.selectbox("Ruas Jalan (Parsial / Keseluruhan)", options=["Semua"] + streets, key="xl_jalan")
        f_status = e2.selectbox("Filter Status Validasi", options=["Semua"] + STATUS_VALIDASI_OPTIONS, key="xl_status")
        inc_thumb = e3.checkbox(
            "Sertakan Thumbnail Foto di Sheet 6",
            value=False,
            help="Nonaktifkan untuk memperkecil ukuran file Excel saat data berjumlah ribuan.",
        )

        if st.button("📥 Generate File Excel 8 Sheet", type="primary"):
            with st.spinner("Menyusun workbook Excel 8 sheet..."):
                with get_session() as session:
                    out_path = export_inventory_excel(
                        session=session,
                        project_id=project_id,
                        include_thumbnails=inc_thumb,
                        nama_jalan_filter=f_jalan,
                        status_filter=f_status,
                    )
            st.success(f"File Excel berhasil dibuat: `{out_path.name}`")
            with open(out_path, "rb") as f:
                st.download_button(
                    label=f"⬇️ Unduh {out_path.name}",
                    data=f.read(),
                    file_name=out_path.name,
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )

    # -------------------------------------------------------------------------
    # TAB 2: PEMETAAN TEMPLATE EXCEL MILIK PENGGUNA
    # -------------------------------------------------------------------------
    with tab_tmpl:
        st.subheader("Import & Isi Template Formulir Survei Excel Milik Pengguna")
        st.caption("Unggah template `.xlsx` formulir survei Anda, lalu petakan kolom header ke field database.")
        tmpl_file = st.file_uploader("Upload Template Excel (.xlsx)", type=["xlsx"], key="tmpl_xl")
        if tmpl_file:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".xlsx") as tmp:
                tmp.write(tmpl_file.getbuffer())
                tmp_path = Path(tmp.name)

            wb = openpyxl.load_workbook(tmp_path)
            sheet_sel = st.selectbox("Pilih Sheet Target", options=wb.sheetnames)
            header_row = st.number_input("Baris Header Kolom", min_value=1, value=1)
            start_row = st.number_input("Baris Awal Penulisan Data", min_value=2, value=header_row + 1)

            ws = wb[sheet_sel]
            headers = [
                str(ws.cell(int(header_row), c).value).strip()
                for c in range(1, ws.max_column + 1)
                if ws.cell(int(header_row), c).value is not None
            ]

            if headers:
                st.markdown("**Pemetaan Kolom Template → Field Database:**")
                mapping = {}
                cols = st.columns(2)
                for idx, h in enumerate(headers):
                    with cols[idx % 2]:
                        mapping[h] = st.selectbox(
                            f"Kolom Template: '{h}'",
                            options=TREE_FIELD_OPTIONS,
                            key=f"map_col_{idx}_{h}",
                        )
                if st.button("📑 Generate Excel Sesuai Template", type="primary"):
                    with get_session() as session:
                        out_tmpl = export_to_user_template(
                            session=session,
                            project_id=project_id,
                            template_path=tmp_path,
                            column_mapping=mapping,
                            sheet_name=sheet_sel,
                            start_row=int(start_row),
                        )
                    st.success(f"Template berhasil diisi: `{out_tmpl.name}`")
                    with open(out_tmpl, "rb") as f:
                        st.download_button(
                            label=f"⬇️ Unduh {out_tmpl.name}",
                            data=f.read(),
                            file_name=out_tmpl.name,
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        )

    # -------------------------------------------------------------------------
    # TAB 3: EXPORT GIS (EPSG:4326)
    # -------------------------------------------------------------------------
    with tab_gis:
        st.subheader("Ekspor Data Spasial GIS (CRS: EPSG:4326)")
        st.caption(
            "Kompatibel dengan QGIS, ArcGIS, dan Google Earth. "
            "Hanya individu pohon yang memiliki koordinat valid yang diekspor ke layer spasial."
        )
        fmt_sel = st.selectbox(
            "Pilih Format Ekspor Spasial",
            options=["geojson", "gpkg", "kml", "kmz", "csv"],
            format_func=lambda x: {
                "geojson": "GeoJSON (.geojson) — QGIS / Web GIS",
                "gpkg": "GeoPackage (.gpkg) — QGIS / ArcGIS",
                "kml": "KML (.kml) — Google Earth",
                "kmz": "KMZ (.kmz) — Google Earth (Terkompresi)",
                "csv": "CSV Spasial (.csv) — Latitude & Longitude",
            }[x],
        )

        if st.button("🗺️ Generate File Spasial GIS", type="primary"):
            try:
                with st.spinner(f"Mengekspor format {fmt_sel.upper()}..."):
                    with get_session() as session:
                        gis_path = export_spatial_data(
                            session=session, project_id=project_id, fmt=fmt_sel
                        )
                st.success(f"File spasial berhasil dibuat: `{gis_path.name}`")
                with open(gis_path, "rb") as f:
                    st.download_button(
                        label=f"⬇️ Unduh {gis_path.name}",
                        data=f.read(),
                        file_name=gis_path.name,
                    )
            except Exception as exc:
                st.error(f"Gagal mengekspor data spasial: {exc}")
