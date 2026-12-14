"""Halaman 11: Rekapitulasi Inventarisasi (Berbasis Individu Pohon Unik)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from database.db import get_session
from database.models import TreeIndividual


def render(project_id: int) -> None:
    st.markdown("## Rekapitulasi Inventarisasi Pohon")
    st.caption("Seluruh angka dihitung berdasarkan individu pohon unik, bukan jumlah foto.")

    with get_session() as session:
        trees = (
            session.query(TreeIndividual)
            .filter(
                TreeIndividual.project_id == project_id,
                TreeIndividual.is_mock_test == False,  # noqa: E712
            )
            .all()
        )

    if not trees:
        st.info("Belum ada data pohon untuk direkapitulasi.")
        return

    df = pd.DataFrame(
        [
            {
                "nama_jalan": t.nama_jalan or "Belum Ditetapkan",
                "sisi_trotoar": t.sisi_trotoar or "Lokasi lainnya",
                "nama_lokal": t.nama_lokal or "Belum teridentifikasi",
                "nama_ilmiah": t.nama_ilmiah or "-",
                "famili": t.famili or "-",
                "status_validasi": t.status_validasi or "",
            }
            for t in trees
        ]
    )

    tab1, tab2, tab3 = st.tabs(
        ["🌳 Rekapitulasi Jenis", "🛣️ Rekapitulasi Lokasi", "📐 Matriks Jenis per Lokasi"]
    )

    with tab1:
        sp = (
            df.groupby(["nama_lokal", "nama_ilmiah", "famili"], as_index=False)
            .size()
            .rename(columns={"size": "Jumlah Individu"})
            .sort_values("Jumlah Individu", ascending=False)
        )
        total = sp["Jumlah Individu"].sum()
        sp["Persentase (%)"] = (sp["Jumlah Individu"] / total * 100.0).round(2)
        sp.insert(0, "No", range(1, len(sp) + 1))
        sp.columns = ["No", "Nama Lokal", "Nama Ilmiah", "Famili", "Jumlah Individu", "Persentase (%)"]
        st.dataframe(sp, use_container_width=True, hide_index=True)

    with tab2:
        rows = []
        for jl, grp in df.groupby("nama_jalan"):
            rows.append(
                {
                    "Nama Jalan / Lokasi": jl,
                    "Trotoar Kanan": int((grp["sisi_trotoar"] == "Trotoar kanan").sum()),
                    "Trotoar Kiri": int((grp["sisi_trotoar"] == "Trotoar kiri").sum()),
                    "Median Jalan": int((grp["sisi_trotoar"] == "Median jalan").sum()),
                    "Lokasi Lainnya": int(
                        (~grp["sisi_trotoar"].isin(["Trotoar kanan", "Trotoar kiri", "Median jalan"])).sum()
                    ),
                    "Total Pohon": len(grp),
                    "Jumlah Jenis": int(grp[grp["nama_lokal"] != "Belum teridentifikasi"]["nama_lokal"].nunique()),
                }
            )
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    with tab3:
        mat = pd.crosstab(df["nama_lokal"], df["nama_jalan"], margins=True, margins_name="Total")
        st.dataframe(mat, use_container_width=True)
