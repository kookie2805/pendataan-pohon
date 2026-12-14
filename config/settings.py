"""Konfigurasi terpusat dan manajemen pengaturan .env."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict

from dotenv import dotenv_values, load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"

DATA_DIR = BASE_DIR / "data"
ORIGINAL_PHOTOS_DIR = DATA_DIR / "original_photos"
THUMBNAILS_DIR = DATA_DIR / "thumbnails"
TEMP_DIR = DATA_DIR / "temp"
REFERENCE_DIR = DATA_DIR / "reference"
EXPORTS_DIR = DATA_DIR / "exports"
BACKUPS_DIR = DATA_DIR / "backups"
DATABASE_DIR = BASE_DIR / "database"
LOGS_DIR = BASE_DIR / "logs"
ASSETS_DIR = BASE_DIR / "assets"

DB_PATH = DATABASE_DIR / "tree_inventory.db"

SUPPORTED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic"}

SISI_TROTOAR_OPTIONS = [
    "Trotoar kanan",
    "Trotoar kiri",
    "Median jalan",
    "Taman",
    "Ruang terbuka hijau",
    "Halaman fasilitas umum",
    "Lokasi lainnya",
]

STATUS_VALIDASI_OPTIONS = [
    "Belum diproses",
    "Sedang diproses",
    "Identifikasi AI selesai",
    "Perlu validasi",
    "Perlu identifikasi ulang",
    "Tervalidasi",
    "Tidak teridentifikasi",
    "Gagal diproses",
]

KONDISI_POHON_OPTIONS = [
    "",
    "Sehat / Baik",
    "Sedang / Cukup",
    "Kurang Sehat / Sakit",
    "Kritis / Miring / Berbahaya",
    "Mati / Kering",
]

APP_COLORS = {
    "primary": "#1B4332",
    "primary_light": "#2D6A4F",
    "sage": "#52B788",
    "sage_soft": "#D8F3DC",
    "bg": "#F8F9FA",
    "surface": "#FFFFFF",
    "muted": "#6C757D",
    "border": "#DEE2E6",
    "warning": "#D97706",
    "danger": "#DC2626",
}


def ensure_directories() -> None:
    """Pastikan seluruh direktori penyimpanan tersedia."""
    for d in [
        DATA_DIR,
        ORIGINAL_PHOTOS_DIR,
        THUMBNAILS_DIR,
        TEMP_DIR,
        REFERENCE_DIR,
        EXPORTS_DIR,
        BACKUPS_DIR,
        DATABASE_DIR,
        LOGS_DIR,
        ASSETS_DIR,
    ]:
        d.mkdir(parents=True, exist_ok=True)


def reload_env() -> None:
    """Muat ulang variabel lingkungan dari file .env."""
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH, override=True)


def get_setting(key: str, default: str = "") -> str:
    """Ambil nilai konfigurasi dari environment, .env, atau Streamlit Secrets (cloud)."""
    reload_env()
    val = os.getenv(key)
    if val is not None and val != "":
        return val
    try:
        import streamlit as st

        if key in st.secrets:
            return str(st.secrets[key])
    except Exception:
        pass
    return default


def get_bool_setting(key: str, default: bool = False) -> bool:
    val = get_setting(key, str(default)).strip().lower()
    return val in {"1", "true", "yes", "ya", "on"}


def get_int_setting(key: str, default: int) -> int:
    try:
        return int(get_setting(key, str(default)))
    except (TypeError, ValueError):
        return default


def get_float_setting(key: str, default: float) -> float:
    try:
        return float(get_setting(key, str(default)))
    except (TypeError, ValueError):
        return default


def save_env_settings(updates: Dict[str, Any]) -> None:
    """Simpan pengaturan ke file .env dengan aman tanpa kehilangan kunci lain."""
    existing: Dict[str, str] = {}
    if ENV_PATH.exists():
        raw = dotenv_values(ENV_PATH)
        for k, v in raw.items():
            if v is not None:
                existing[k] = v

    for k, v in updates.items():
        if isinstance(v, bool):
            existing[k] = "true" if v else "false"
        elif v is None:
            existing[k] = ""
        else:
            existing[k] = str(v)

    lines = [
        "# Konfigurasi Semarang Tree Inventory - AI Tree Identification System",
    ]
    for k, v in existing.items():
        clean_v = v.replace("\n", "").replace("\r", "")
        lines.append(f"{k}={clean_v}")

    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    reload_env()


def mask_secret(secret: str) -> str:
    """Sembunyikan API key agar tidak pernah tampil utuh di log atau UI."""
    if not secret:
        return "(kosong)"
    if len(secret) <= 8:
        return "*" * len(secret)
    return f"{secret[:4]}{'*' * (len(secret) - 8)}{secret[-4:]}"


ensure_directories()
reload_env()
