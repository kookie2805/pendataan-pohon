"""Halaman 10: Peta Persebaran GIS Interaktif (Folium + MarkerCluster + Pewarnaan)."""
from __future__ import annotations

import streamlit as st
from streamlit_folium import st_folium

from config.settings import STATUS_VALIDASI_OPTIONS
from database.db import get_session
from database.models import TreeIndividual
from modules.gis_export import build_folium_map, get_georeferenced_trees


def render(project_id: int) -> None:
    st.markdown("## Peta Persebaran Pohon (GIS — EPSG:4326)")
    st.caption(
        "Menampilkan titik individu pohon yang memiliki koordinat valid. "
        "Data tanpa koordinat tetap tersimpan di database dan tidak dibuat titik palsu."
    )

    with get_session() as session:
        total_all = (
            session.query(TreeIndividual)
            .filter(
                TreeIndividual.project_id == project_id,
                TreeIndividual.is_mock_test == False,  # noqa: E712
            )
            .count()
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
        species_list = sorted(
            {
                r[0]
                for r in session.query(TreeIndividual.nama_lokal)
                .filter(TreeIndividual.project_id == project_id)
                .distinct()
                .all()
                if r[0]
            }
        )

    f1, f2, f3, f4, f5 = st.columns(5)
    f_street = f1.selectbox("Ruas Jalan", options=["Semua"] + streets, key="map_street")
    f_status = f2.selectbox("Status Validasi", options=["Semua"] + STATUS_VALIDASI_OPTIONS, key="map_status")
    f_species = f3.selectbox("Jenis Pohon", options=["Semua"] + species_list, key="map_sp")
    color_by = f4.selectbox(
        "Pewarnaan Marker",
        options=[
            "Status validasi",
            "Jenis pohon",
            "Lokasi survei",
            "Sisi trotoar",
            "Tingkat keyakinan",
        ],
    )
    basemap = f5.selectbox("Basemap", options=["OpenStreetMap", "CartoDB Positron", "Esri Satellite"])
    use_cluster = st.checkbox("Aktifkan Marker Clustering (disarankan untuk ratusan/ribuan titik)", value=True)

    with get_session() as session:
        geo_trees = get_georeferenced_trees(
            session=session,
            project_id=project_id,
            nama_jalan=f_street,
            status_filter=f_status,
            species_filter=f_species,
        )
        fmap = build_folium_map(
            session=session,
            trees=geo_trees,
            color_by=color_by,
            use_cluster=use_cluster,
            basemap=basemap,
        )

    no_coord = max(0, total_all - len(geo_trees))
    st.caption(
        f"Ditampilkan: **{len(geo_trees):,} individu pohon berkoordinat** "
        f"(Total proyek: {total_all:,}; tanpa koordinat / terfilter: {no_coord:,})."
    )
    st_folium(fmap, width=None, height=560, returned_objects=[])
