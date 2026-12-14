"""Fungsi utilitas: logging aman, natural sort, folder picker Windows, klasifikasi subfolder, haversine."""
from __future__ import annotations

import hashlib
import logging
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from config.settings import LOGS_DIR, ensure_directories


class SecretRedactingFilter(logging.Filter):
    """Filter logging untuk mencegah API key bocor ke file log."""

    PATTERNS = [
        re.compile(r"(api[-_]?key\s*[=:]\s*)([A-Za-z0-9_\-\.]{8,})", re.IGNORECASE),
        re.compile(r"(AIza[0-9A-Za-z\-_]{20,})"),
        re.compile(r"(2b10[0-9A-Za-z]{16,})"),
    ]

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        redacted = msg
        for pat in self.PATTERNS:
            if pat.groups == 2:
                redacted = pat.sub(r"\1***REDACTED***", redacted)
            else:
                redacted = pat.sub("***REDACTED***", redacted)
        if redacted != msg:
            record.msg = redacted
            record.args = ()
        return True


def get_logger(name: str = "tree_inventory") -> logging.Logger:
    """Inisialisasi logger aplikasi dengan redaksi API key."""
    ensure_directories()
    logger = logging.getLogger(name)
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        fmt = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        fh = logging.FileHandler(LOGS_DIR / "app.log", encoding="utf-8")
        fh.setFormatter(fmt)
        fh.addFilter(SecretRedactingFilter())
        logger.addHandler(fh)
    return logger


def natural_sort_key(text: str) -> List:
    """Natural sorting agar '2.jpg' muncul sebelum '10.jpg' dan '78a' berurutan."""
    return [
        int(tok) if tok.isdigit() else tok.lower()
        for tok in re.split(r"(\d+)", str(text or ""))
    ]


def compute_sha256(file_path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Hitung SHA-256 secara streaming (hemat RAM untuk ribuan foto)."""
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def haversine_meters(
    lat1: Optional[float],
    lon1: Optional[float],
    lat2: Optional[float],
    lon2: Optional[float],
) -> Optional[float]:
    """Hitung jarak dua koordinat geografis dalam meter."""
    if None in (lat1, lon1, lat2, lon2):
        return None
    r = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    )
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def open_windows_folder_picker(
    title: str = "Pilih Folder Foto Survei Pohon",
    initial_dir: Optional[str] = None,
) -> Optional[str]:
    """Buka dialog File Explorer Windows secara native via subprocess tkinter."""
    init = (initial_dir or "").replace("\\", "\\\\").replace("'", "\\'")
    safe_title = title.replace("'", "\\'")
    script = (
        "import tkinter as tk\n"
        "from tkinter import filedialog\n"
        "root = tk.Tk()\n"
        "root.withdraw()\n"
        "root.attributes('-topmost', True)\n"
        f"path = filedialog.askdirectory(title='{safe_title}', initialdir='{init}' or None)\n"
        "root.destroy()\n"
        "print(path or '')\n"
    )
    try:
        res = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            timeout=120,
        )
        picked = (res.stdout or "").strip()
        return picked if picked else None
    except Exception:
        return None


def classify_subfolder_metadata(
    root_folder: Path, file_path: Path
) -> Dict[str, Optional[str]]:
    """
    Klasifikasi otomatis nama ruas jalan, lokasi, dan sisi trotoar dari struktur subfolder.
    Catatan: tidak menebak sisi kanan/kiri kecuali nama subfolder secara eksplisit menyebutkannya.
    """
    try:
        rel_parts = file_path.parent.relative_to(root_folder).parts
    except ValueError:
        rel_parts = (file_path.parent.name,)

    if not rel_parts:
        rel_parts = (root_folder.name,)

    nama_jalan: Optional[str] = None
    sisi_trotoar: Optional[str] = None
    segmen: Optional[str] = None

    side_patterns: List[Tuple[re.Pattern, str]] = [
        (re.compile(r"\b(kanan|trotoar[\s_-]*kanan|kn|right)\b", re.I), "Trotoar kanan"),
        (re.compile(r"\b(kiri|trotoar[\s_-]*kiri|kr|left)\b", re.I), "Trotoar kiri"),
        (re.compile(r"\b(median|tengah)\b", re.I), "Median jalan"),
        (re.compile(r"\b(taman|park)\b", re.I), "Taman"),
        (re.compile(r"\b(rth|ruang[\s_-]*terbuka[\s_-]*hijau)\b", re.I), "Ruang terbuka hijau"),
        (re.compile(r"\b(halaman|fasum|fasilitas[\s_-]*umum)\b", re.I), "Halaman fasilitas umum"),
    ]

    for part in rel_parts:
        clean = re.sub(r"[-_]+", " ", part).strip()
        low = clean.lower()

        # Deteksi sisi trotoar jika disebut eksplisit
        for pat, label in side_patterns:
            if pat.search(clean):
                if sisi_trotoar is None:
                    sisi_trotoar = label
                break

        # Deteksi segmen
        if re.search(r"\b(segmen|segment|zona|zone|blok|seksi)\b", low):
            segmen = clean.title()
            continue

        # Deteksi ruas jalan atau lokasi utama
        is_pure_side = any(
            re.fullmatch(
                r"(trotoar\s*)?(kanan|kiri|kn|kr|median|median\s*jalan|right|left)",
                low,
            )
            for _ in [0]
        )
        if not is_pure_side and nama_jalan is None:
            formatted = clean.title()
            formatted = re.sub(r"^Jl\.?\s+", "Jl. ", formatted, flags=re.I)
            formatted = re.sub(r"^Jalan\s+", "Jl. ", formatted, flags=re.I)
            nama_jalan = formatted

    if nama_jalan is None and rel_parts:
        formatted = re.sub(r"[-_]+", " ", rel_parts[0]).strip().title()
        formatted = re.sub(r"^Jl\.?\s+", "Jl. ", formatted, flags=re.I)
        nama_jalan = formatted

    return {
        "nama_jalan": nama_jalan,
        "sisi_trotoar": sisi_trotoar,
        "segmen": segmen,
        "subfolder_rel": "/".join(rel_parts),
    }


def make_location_code(name: str, length: int = 3) -> str:
    """Buat singkatan kode lokasi 3 huruf untuk penomoran pohon (misal: Pandanaran -> PND)."""
    if not name:
        return "LOK"
    cleaned = re.sub(r"^(jl\.?|jalan|taman|tmn\.?)\s+", "", name.strip(), flags=re.I)
    words = re.findall(r"[A-Za-z]+", cleaned)
    if not words:
        return "LOK"
    if len(words) >= 2:
        code = "".join(w[0] for w in words[:length])
        if len(code) < length:
            code += words[0][1 : 1 + (length - len(code))]
        return code.upper()[:length]
    word = words[0].upper()
    consonants = "".join(ch for ch in word if ch not in "AEIOU")
    if len(consonants) >= length:
        return consonants[:length]
    return (word + "XXX")[:length]


def side_to_code(sisi: Optional[str]) -> str:
    """Konversi nama sisi trotoar ke kode singkat 2 huruf."""
    mapping = {
        "Trotoar kanan": "KN",
        "Trotoar kiri": "KR",
        "Median jalan": "MD",
        "Taman": "TM",
        "Ruang terbuka hijau": "RT",
        "Halaman fasilitas umum": "FU",
        "Lokasi lainnya": "LN",
    }
    return mapping.get(sisi or "", "XX")


def format_file_size(num_bytes: Optional[int]) -> str:
    if not num_bytes:
        return "0 B"
    for unit in ["B", "KB", "MB", "GB"]:
        if num_bytes < 1024.0:
            return f"{num_bytes:.1f} {unit}"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f} TB"
