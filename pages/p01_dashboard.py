"""Halaman 1: Dashboard Inventarisasi Pohon (data aktual dari SQLite)."""
from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from database.db import get_session
from database.models import Photo, TreeIndividual


def render(project_id: int) -> None:
    st.markdown("## Dashboard Inventarisasi Pohon")
    st.caption("Ringkasan data aktual dari database lokal (dihitung berdasarkan individu pohon unik).")

    with get_session() as session:
        trees = (
            session.query(TreeIndividual)
            .filter(
                TreeIndividual.project_id == project_id,
                TreeIndividual.is_mock_test == False,  # noqa: E712
            )
            .all()
        )
        total_photos = (
            session.query(Photo).filter(Photo.project_id == project_id).count()
        )

    total_trees = len(trees)
    if total_trees == 0 and total_photos == 0:
        st.info(
            "Belum ada data pohon pada proyek ini. Mulai dari menu **Upload Foto** "
            "untuk memindai folder lokal foto survei Anda."
        )
        return

    df = pd.DataFrame(
        [
            {
                "id": t.id,
                "nama_jalan": t.nama_jalan or "Belum Ditetapkan",
                "sisi_trotoar": t.sisi_trotoar or "Belum Ditetapkan",
                "nama_lokal": t.nama_lokal or "Belum teridentifikasi",
                "nama_ilmiah": t.nama_ilmiah or "",
                "famili": t.famili or "Belum teridentifikasi",
                "tingkat_keyakinan": t.tingkat_keyakinan or "Belum dapat dinilai",
                "status_validasi": t.status_validasi or "Belum diproses",
            }
            for t in trees
        ]
    )

    identified_species = df[df["nama_lokal"] != "Belum teridentifikasi"]["nama_lokal"].nunique()
    identified_families = df[df["famili"] != "Belum teridentifikasi"]["famili"].nunique()
    total_locations = df[df["nama_jalan"] != "Belum Ditetapkan"]["nama_jalan"].nunique()
    validated_cnt = int((df["status_validasi"] == "Tervalidasi").sum())
    unvalidated_cnt = total_trees - validated_cnt
    unidentified_cnt = int(
        df["status_validasi"].isin(["Belum diproses", "Tidak teridentifikasi", "Gagal diproses"]).sum()
    )
    processed_cnt = int((df["status_validasi"] != "Belum diproses").sum())
    progress_pct = (processed_cnt / total_trees * 100.0) if total_trees else 0.0

    # Baris KPI 1
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Total Individu Pohon", f"{total_trees:,}")
    c2.metric("Total Foto", f"{total_photos:,}")
    c3.metric("Total Jenis Pohon", f"{identified_species:,}")
    c4.metric("Total Famili", f"{identified_families:,}")
    c5.metric("Total Lokasi / Ruas", f"{total_locations:,}")

    # Baris KPI 2
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Pohon Tervalidasi", f"{validated_cnt:,}")
    k2.metric("Belum Tervalidasi", f"{unvalidated_cnt:,}")
    k3.metric("Belum Teridentifikasi", f"{unidentified_cnt:,}")
    k4.metric("Progres Pengolahan", f"{progress_pct:.1f}%")
    st.progress(min(1.0, progress_pct / 100.0))

    st.divider()

    # Grafik baris 1: Komposisi jenis & Top 10
    g1, g2 = st.columns(2)
    with g1:
        st.subheader("Komposisi Jenis Pohon")
        sp_counts = df["nama_lokal"].value_counts().reset_index()
        sp_counts.columns = ["Jenis Pohon", "Jumlah"]
        fig1 = px.pie(
            sp_counts.head(12),
            names="Jenis Pohon",
            values="Jumlah",
            hole=0.42,
            color_discrete_sequence=px.colors.sequential.Greens_r,
        )
        fig1.update_layout(margin=dict(t=10, b=10, l=10, r=10), height=340)
        st.plotly_chart(fig1, use_container_width=True)

    with g2:
        st.subheader("10 Jenis Pohon Terbanyak")
        top10 = sp_counts.head(10).iloc[::-1]
        fig2 = px.bar(
            top10,
            x="Jumlah",
            y="Jenis Pohon",
            orientation="h",
            text="Jumlah",
            color_discrete_sequence=["#2D6A4F"],
        )
        fig2.update_layout(margin=dict(t=10, b=10, l=10, r=10), height=340)
        st.plotly_chart(fig2, use_container_width=True)

    # Grafik baris 2: Per ruas jalan & per sisi trotoar
    g3, g4 = st.columns(2)
    with g3:
        st.subheader("Jumlah Pohon per Ruas Jalan")
        loc_counts = df["nama_jalan"].value_counts().head(15).reset_index()
        loc_counts.columns = ["Ruas Jalan", "Jumlah"]
        fig3 = px.bar(
            loc_counts,
            x="Ruas Jalan",
            y="Jumlah",
            text="Jumlah",
            color_discrete_sequence=["#1B4332"],
        )
        fig3.update_layout(margin=dict(t=10, b=10, l=10, r=10), height=340)
        st.plotly_chart(fig3, use_container_width=True)

    with g4:
        st.subheader("Jumlah Pohon per Sisi Trotoar")
        side_counts = df["sisi_trotoar"].value_counts().reset_index()
        side_counts.columns = ["Sisi Trotoar", "Jumlah"]
        fig4 = px.bar(
            side_counts,
            x="Sisi Trotoar",
            y="Jumlah",
            text="Jumlah",
            color_discrete_sequence=["#52B788"],
        )
        fig4.update_layout(margin=dict(t=10, b=10, l=10, r=10), height=340)
        st.plotly_chart(fig4, use_container_width=True)

    # Grafik baris 3: Keyakinan AI & Progres Validasi
    g5, g6 = st.columns(2)
    with g5:
        st.subheader("Distribusi Tingkat Keyakinan AI")
        conf_counts = df["tingkat_keyakinan"].value_counts().reset_index()
        conf_counts.columns = ["Tingkat Keyakinan", "Jumlah"]
        fig5 = px.bar(
            conf_counts,
            x="Tingkat Keyakinan",
            y="Jumlah",
            text="Jumlah",
            color="Tingkat Keyakinan",
            color_discrete_map={
                "Keyakinan tinggi": "#15803D",
                "Keyakinan sedang": "#D97706",
                "Keyakinan rendah": "#DC2626",
                "Belum dapat dinilai": "#6B7280",
            },
        )
        fig5.update_layout(showlegend=False, margin=dict(t=10, b=10, l=10, r=10), height=320)
        st.plotly_chart(fig5, use_container_width=True)

    with g6:
        st.subheader("Progres Validasi Data")
        val_counts = df["status_validasi"].value_counts().reset_index()
        val_counts.columns = ["Status", "Jumlah"]
        fig6 = px.bar(
            val_counts,
            x="Status",
            y="Jumlah",
            text="Jumlah",
            color_discrete_sequence=["#40916C"],
        )
        fig6.update_layout(margin=dict(t=10, b=10, l=10, r=10), height=320)
        st.plotly_chart(fig6, use_container_width=True)

    # Grafik baris 4: Komposisi jenis per lokasi (stacked bar)
    st.subheader("Komposisi Jenis Pohon per Lokasi")
    top_locs = df["nama_jalan"].value_counts().head(10).index.tolist()
    df_sub = df[df["nama_jalan"].isin(top_locs)]
    cross = df_sub.groupby(["nama_jalan", "nama_lokal"]).size().reset_index(name="Jumlah")
    fig7 = px.bar(
        cross,
        x="nama_jalan",
        y="Jumlah",
        color="nama_lokal",
        barmode="stack",
    )
    fig7.update_layout(
        xaxis_title="Ruas Jalan / Lokasi",
        yaxis_title="Jumlah Individu Pohon",
        legend_title="Jenis Pohon",
        height=380,
    )
    st.plotly_chart(fig7, use_container_width=True)
