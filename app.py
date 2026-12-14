"""
Semarang Tree Inventory – AI Tree Identification System
Entrypoint utama aplikasi Streamlit.
"""
from __future__ import annotations

import streamlit as st

from config.settings import ensure_directories, get_bool_setting
from database.db import get_session, init_db
from database.models import Project
from pages import (
    p01_dashboard,
    p02_projects,
    p03_upload,
    p04_timemark,
    p05_ai_identification,
    p06_validation,
    p07_database,
    p08_grouping_numbering,
    p09_duplicates,
    p10_map,
    p11_recap,
    p12_export,
    p13_species_ref,
    p14_settings,
)

st.set_page_config(
    page_title="Semarang Tree Inventory – AI Tree Identification System",
    page_icon="🌳",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Tema visual profesional: Hijau tua, Hijau sage, Putih, Abu-abu muda
st.markdown(
    """
    <style>
        .stApp {
            background-color: #F8F9FA;
        }
        [data-testid="stSidebar"] {
            background-color: #1B4332;
            color: #FFFFFF;
        }
        [data-testid="stSidebar"] * {
            color: #F8F9FA;
        }
        [data-testid="stSidebar"] .stSelectbox label,
        [data-testid="stSidebar"] .stRadio label {
            color: #D8F3DC !important;
        }
        [data-testid="stSidebar"] [data-baseweb="select"] div {
            color: #1B4332 !important;
        }
        div[data-testid="stMetric"] {
            background-color: #FFFFFF;
            border: 1px solid #DEE2E6;
            border-left: 4px solid #2D6A4F;
            padding: 12px 16px;
            border-radius: 8px;
        }
        h1, h2, h3 {
            color: #1B4332;
        }
        .sidebar-brand {
            padding: 8px 0 12px 0;
            border-bottom: 1px solid rgba(216, 243, 220, 0.25);
            margin-bottom: 12px;
        }
    </style>
    """,
    unsafe_allow_html=True,
)

ensure_directories()
init_db()

MENU_ITEMS = [
    ("Dashboard", p01_dashboard),
    ("Manajemen Proyek", p02_projects),
    ("Upload Foto", p03_upload),
    ("Ekstraksi Timemark", p04_timemark),
    ("AI Identification", p05_ai_identification),
    ("Validasi Pohon", p06_validation),
    ("Database Inventarisasi", p07_database),
    ("Pengelompokan dan Penomoran", p08_grouping_numbering),
    ("Duplicate Review", p09_duplicates),
    ("Peta Persebaran", p10_map),
    ("Rekapitulasi", p11_recap),
    ("Export Data", p12_export),
    ("Referensi Jenis Pohon", p13_species_ref),
    ("Settings", p14_settings),
]

with st.sidebar:
    st.markdown(
        """
        <div class="sidebar-brand">
            <div style="font-size:1.15rem;font-weight:700;color:#FFFFFF;">🌳 Semarang Tree Inventory</div>
            <div style="font-size:0.78rem;color:#D8F3DC;">AI Tree Identification System</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if get_bool_setting("OFFLINE_MODE", False):
        st.caption("📴 Mode Offline Aktif")

    with get_session() as session:
        projects = session.query(Project).order_by(Project.id.asc()).all()

    if not projects:
        st.error("Tidak ada proyek aktif.")
        st.stop()

    selected_project = st.selectbox(
        "Proyek Aktif",
        options=projects,
        format_func=lambda p: p.name,
        key="active_project_select",
    )

    st.markdown("---")
    menu_names = [m[0] for m in MENU_ITEMS]
    selected_menu = st.radio(
        "Menu Navigasi",
        options=menu_names,
        label_visibility="collapsed",
        key="main_sidebar_menu",
    )

page_map = dict(MENU_ITEMS)
page_module = page_map[selected_menu]
page_module.render(selected_project.id)
