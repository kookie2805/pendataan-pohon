"""Ekstraksi watermark Timemark / GPS Map Camera dengan OCR dan rekonsiliasi prioritas sumber data."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageOps

from database.models import Photo, TreeIndividual
from utils.helpers import get_logger, haversine_meters

logger = get_logger("timemark_ocr")

_OCR_ENGINE_NAME: Optional[str] = None
_OCR_READER = None


def get_ocr_engine_status() -> Dict[str, Any]:
    """Periksa engine OCR yang tersedia (EasyOCR, RapidOCR, atau PaddleOCR)."""
    global _OCR_ENGINE_NAME
    if _OCR_ENGINE_NAME:
        return {"available": True, "engine": _OCR_ENGINE_NAME}

    for mod_name, label in [
        ("rapidocr_onnxruntime", "RapidOCR (ONNX)"),
        ("easyocr", "EasyOCR"),
        ("paddleocr", "PaddleOCR"),
    ]:
        try:
            __import__(mod_name)
            return {"available": True, "engine": label}
        except Exception:
            continue
    return {"available": False, "engine": "Tidak terpasang (mode parser EXIF/manual)"}


def _init_ocr_reader():
    global _OCR_ENGINE_NAME, _OCR_READER
    if _OCR_READER is not None:
        return _OCR_ENGINE_NAME, _OCR_READER

    # 1. RapidOCR (sangat cepat di CPU Windows, berbasis PaddleOCR ONNX)
    try:
        from rapidocr_onnxruntime import RapidOCR

        _OCR_READER = RapidOCR()
        _OCR_ENGINE_NAME = "RapidOCR (ONNX)"
        logger.info("Engine OCR aktif: RapidOCR")
        return _OCR_ENGINE_NAME, _OCR_READER
    except Exception:
        pass

    # 2. EasyOCR
    try:
        import easyocr

        _OCR_READER = easyocr.Reader(["id", "en"], gpu=False, verbose=False)
        _OCR_ENGINE_NAME = "EasyOCR"
        logger.info("Engine OCR aktif: EasyOCR")
        return _OCR_ENGINE_NAME, _OCR_READER
    except Exception:
        pass

    # 3. PaddleOCR
    try:
        from paddleocr import PaddleOCR

        _OCR_READER = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
        _OCR_ENGINE_NAME = "PaddleOCR"
        logger.info("Engine OCR aktif: PaddleOCR")
        return _OCR_ENGINE_NAME, _OCR_READER
    except Exception:
        pass

    return None, None


def _extract_candidate_regions(image_path: Path) -> List[np.ndarray]:
    """Ambil area kandidat watermark (bawah 30% dan atas 18%) dengan peningkatan kontras."""
    with Image.open(image_path) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        # Batasi lebar ke 1600px agar OCR cepat dan hemat RAM
        if img.width > 1600:
            ratio = 1600 / img.width
            img = img.resize((1600, int(img.height * ratio)), Image.Resampling.LANCZOS)
        arr = np.array(img)

    h, w = arr.shape[:2]
    bottom = arr[int(h * 0.68) : h, 0:w]
    top = arr[0 : int(h * 0.18), 0:w]
    return [bottom, top]


def run_ocr_on_image(image_path: Path) -> Tuple[str, str]:
    """Jalankan OCR pada area watermark foto. Mengembalikan (teks_mentah, nama_engine)."""
    engine_name, reader = _init_ocr_reader()
    if reader is None:
        return "", "none"

    regions = _extract_candidate_regions(image_path)
    lines: List[str] = []

    for region in regions:
        try:
            # Konversi RGB -> BGR untuk OpenCV/RapidOCR
            bgr = cv2.cvtColor(region, cv2.COLOR_RGB2BGR)
            if engine_name == "RapidOCR (ONNX)":
                res, _ = reader(bgr)
                if res:
                    for item in res:
                        txt = str(item[1]).strip()
                        if txt:
                            lines.append(txt)
            elif engine_name == "EasyOCR":
                res = reader.readtext(bgr, detail=0)
                for txt in res:
                    t = str(txt).strip()
                    if t:
                        lines.append(t)
            elif engine_name == "PaddleOCR":
                res = reader.ocr(bgr, cls=True)
                if res and res[0]:
                    for item in res[0]:
                        txt = str(item[1][0]).strip()
                        if txt:
                            lines.append(txt)
        except Exception as exc:
            logger.warning("OCR region error pada %s: %s", image_path.name, exc)

    # Hilangkan duplikasi baris berurutan sambil menjaga urutan
    deduped: List[str] = []
    for ln in lines:
        if ln not in deduped:
            deduped.append(ln)
    return "\n".join(deduped), engine_name or "none"


def parse_watermark_text(raw_text: str) -> Dict[str, Any]:
    """
    Parse teks hasil OCR dari watermark Timemark maupun GPS Map Camera.
    Tidak pernah mengarang informasi yang tidak ditemukan pada teks.
    """
    parsed: Dict[str, Any] = {
        "tanggal": "",
        "jam": "",
        "latitude": None,
        "longitude": None,
        "alamat": "",
        "kecamatan": "",
        "kelurahan": "",
        "nama_jalan": "",
        "nama_lokasi": "",
        "nama_surveyor": "",
        "nomor_pohon": "",
        "catatan": "",
        "nama_kegiatan": "",
    }
    if not raw_text or not raw_text.strip():
        return parsed

    text = raw_text.replace("°", " ").replace("º", " ")

    # 1. Koordinat: format "Lat -7.060877 Long 110.414775" atau "-7.060877, 110.414775"
    coord_m = re.search(
        r"Lat(?:itude)?\s*[:=]?\s*([-+]?\d{1,2}[.,]\d{3,8})[\s,;]+Lon(?:g|gitude)?\s*[:=]?\s*([-+]?\d{1,3}[.,]\d{3,8})",
        text,
        re.IGNORECASE,
    )
    if not coord_m:
        coord_m = re.search(
            r"([-+]?\d{1,2}\.\d{4,8})\s*[,;\s]+\s*([-+]?1\d{2}\.\d{4,8})",
            text,
        )
    if coord_m:
        try:
            lat = float(coord_m.group(1).replace(",", "."))
            lon = float(coord_m.group(2).replace(",", "."))
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                parsed["latitude"] = round(lat, 7)
                parsed["longitude"] = round(lon, 7)
        except ValueError:
            pass

    # 2. Tanggal (DD/MM/YYYY, DD-MM-YYYY, YYYY-MM-DD, atau "12 Des 2026")
    d_m = re.search(r"\b(\d{4})[-/](\d{2})[-/](\d{2})\b", text)
    if d_m:
        parsed["tanggal"] = f"{d_m.group(1)}-{d_m.group(2)}-{d_m.group(3)}"
    else:
        d_m2 = re.search(r"\b(\d{1,2})[-/](\d{1,2})[-/](\d{4})\b", text)
        if d_m2:
            dd, mm, yyyy = int(d_m2.group(1)), int(d_m2.group(2)), int(d_m2.group(3))
            if 1 <= mm <= 12 and 1 <= dd <= 31:
                parsed["tanggal"] = f"{yyyy:04d}-{mm:02d}-{dd:02d}"

    # 3. Jam (HH:MM(:SS) AM/PM atau 24-jam)
    t_m = re.search(r"\b(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(AM|PM)?\b", text, re.IGNORECASE)
    if t_m:
        hh = int(t_m.group(1))
        mi = int(t_m.group(2))
        ss = int(t_m.group(3)) if t_m.group(3) else 0
        ampm = (t_m.group(4) or "").upper()
        if ampm == "PM" and hh < 12:
            hh += 12
        elif ampm == "AM" and hh == 12:
            hh = 0
        if 0 <= hh <= 23 and 0 <= mi <= 59:
            parsed["jam"] = f"{hh:02d}:{mi:02d}:{ss:02d}"

    # 4. Kecamatan & Kelurahan
    kec_m = re.search(r"Kec(?:amatan)?\.?\s+([A-Za-z\s]{3,35}?)(?:,|\n|$)", text, re.IGNORECASE)
    if kec_m:
        parsed["kecamatan"] = kec_m.group(1).strip()

    kel_m = re.search(r"Kel(?:urahan)?\.?\s+([A-Za-z\s]{3,35}?)(?:,|\n|$)", text, re.IGNORECASE)
    if kel_m:
        parsed["kelurahan"] = kel_m.group(1).strip()

    # 5. Alamat / Nama Jalan
    jl_m = re.search(r"((?:Jl\.?|Jalan)\s+[A-Za-z0-9\s\.\-]{3,60}?)(?:,|\n|$)", text, re.IGNORECASE)
    if jl_m:
        parsed["nama_jalan"] = jl_m.group(1).strip()

    addr_lines = [
        ln.strip()
        for ln in raw_text.splitlines()
        if any(
            kw in ln.lower()
            for kw in ("jl.", "jalan", "semarang", "jawa tengah", "kec.", "kecamatan", "indonesia")
        )
    ]
    if addr_lines:
        parsed["alamat"] = ", ".join(addr_lines[:3])

    # 6. Surveyor, Nomor Pohon, Catatan, Kegiatan
    surv_m = re.search(r"(?:Surveyor|Petugas|Nama)\s*[:=]\s*([^\n]+)", raw_text, re.IGNORECASE)
    if surv_m:
        parsed["nama_surveyor"] = surv_m.group(1).strip()

    no_m = re.search(
        r"(?:No\.?\s*Pohon|Nomor\s*Pohon|Tree\s*No\.?|ID\s*Pohon)\s*[:=#]?\s*([A-Za-z0-9\-/]+)",
        raw_text,
        re.IGNORECASE,
    )
    if no_m:
        parsed["nomor_pohon"] = no_m.group(1).strip()

    note_m = re.search(r"(?:Note|Catatan|Ket(?:erangan)?)\s*[:=]\s*([^\n]+)", raw_text, re.IGNORECASE)
    if note_m:
        note_val = note_m.group(1).strip()
        if "captured by gps map camera" not in note_val.lower():
            parsed["catatan"] = note_val

    keg_m = re.search(r"(?:Kegiatan|Proyek|Project|Activity)\s*[:=]\s*([^\n]+)", raw_text, re.IGNORECASE)
    if keg_m:
        parsed["nama_kegiatan"] = keg_m.group(1).strip()

    return parsed


def extract_and_save_timemark(photo: Photo, tree: Optional[TreeIndividual] = None) -> Dict[str, Any]:
    """Jalankan OCR pada satu foto, simpan hasil OCR, dan rekonsiliasi ke individu pohon."""
    img_path = Path(photo.original_path)
    if not img_path.exists():
        return {"ok": False, "error": f"File tidak ditemukan: {img_path}"}

    raw_text, engine = run_ocr_on_image(img_path)
    parsed = parse_watermark_text(raw_text)

    photo.ocr_raw_text = raw_text
    photo.ocr_json = json.dumps({"engine": engine, **parsed}, ensure_ascii=False)
    photo.ocr_lat = parsed.get("latitude")
    photo.ocr_lon = parsed.get("longitude")
    photo.ocr_date = parsed.get("tanggal", "")
    photo.ocr_time = parsed.get("jam", "")
    photo.ocr_address = parsed.get("alamat", "")
    photo.ocr_surveyor = parsed.get("nama_surveyor", "")
    photo.ocr_tree_number = parsed.get("nomor_pohon", "")
    photo.ocr_notes = parsed.get("catatan", "")
    photo.ocr_processed = True

    if tree is not None:
        reconcile_tree_metadata(tree, photo, parsed_ocr=parsed)

    return {"ok": True, "engine": engine, "parsed": parsed, "raw_text": raw_text}


def reconcile_tree_metadata(
    tree: TreeIndividual,
    photo: Photo,
    parsed_ocr: Optional[Dict[str, Any]] = None,
    coord_conflict_threshold_m: float = 30.0,
) -> None:
    """
    Terapkan prioritas sumber data:
    1. Data Excel/CSV Timemark yang dicocokkan
    2. Metadata EXIF
    3. Informasi watermark OCR
    4. Input manual pengguna (tidak menimpa input manual yang sudah diisi bila sumber lebih tinggi kosong)
    Tandai konflik bila koordinat antar sumber berbeda signifikan (> 30m).
    """
    conflicts: List[str] = []

    # Kumpulkan kandidat koordinat berdasarkan prioritas
    coord_sources: List[Tuple[str, float, float]] = []
    if photo.import_lat is not None and photo.import_lon is not None:
        coord_sources.append(("Excel Timemark", photo.import_lat, photo.import_lon))
    if photo.exif_lat is not None and photo.exif_lon is not None:
        coord_sources.append(("EXIF", photo.exif_lat, photo.exif_lon))
    if photo.ocr_lat is not None and photo.ocr_lon is not None:
        coord_sources.append(("OCR Watermark", photo.ocr_lat, photo.ocr_lon))

    if coord_sources:
        if tree.sumber_koordinat != "Manual":
            src, lat, lon = coord_sources[0]
            tree.latitude = lat
            tree.longitude = lon
            tree.sumber_koordinat = src

        # Cek selisih antar sumber
        for i in range(len(coord_sources)):
            for j in range(i + 1, len(coord_sources)):
                s1, la1, lo1 = coord_sources[i]
                s2, la2, lo2 = coord_sources[j]
                dist = haversine_meters(la1, lo1, la2, lo2)
                if dist is not None and dist > coord_conflict_threshold_m:
                    conflicts.append(
                        f"Selisih koordinat {s1} vs {s2}: {dist:.1f} meter"
                    )

    # Prioritas Tanggal & Jam
    if tree.sumber_waktu != "Manual":
        if photo.import_date:
            tree.tanggal_survei = photo.import_date
            tree.jam_survei = photo.import_time or tree.jam_survei
            tree.sumber_waktu = "Excel Timemark"
        elif photo.exif_datetime:
            from modules.exif_reader import parse_exif_datetime

            d_s, t_s = parse_exif_datetime(photo.exif_datetime)
            if d_s:
                tree.tanggal_survei = d_s
                tree.jam_survei = t_s
                tree.sumber_waktu = "EXIF"
        elif photo.ocr_date:
            tree.tanggal_survei = photo.ocr_date
            tree.jam_survei = photo.ocr_time or tree.jam_survei
            tree.sumber_waktu = "OCR Watermark"

    # Alamat, Kecamatan, Kelurahan, Surveyor, Nomor Pohon
    if photo.import_address:
        tree.alamat_terdeteksi = photo.import_address
    elif photo.ocr_address and not tree.alamat_terdeteksi:
        tree.alamat_terdeteksi = photo.ocr_address

    if parsed_ocr:
        if parsed_ocr.get("kecamatan") and not tree.kecamatan:
            tree.kecamatan = parsed_ocr["kecamatan"]
        if parsed_ocr.get("kelurahan") and not tree.kelurahan:
            tree.kelurahan = parsed_ocr["kelurahan"]
        if parsed_ocr.get("nama_jalan") and not tree.nama_jalan:
            tree.nama_jalan = parsed_ocr["nama_jalan"]
        if parsed_ocr.get("nama_kegiatan") and not tree.nama_kegiatan:
            tree.nama_kegiatan = parsed_ocr["nama_kegiatan"]

    if photo.import_surveyor:
        tree.nama_surveyor = photo.import_surveyor
    elif photo.ocr_surveyor and not tree.nama_surveyor:
        tree.nama_surveyor = photo.ocr_surveyor

    if photo.import_tree_number and not tree.nomor_pohon:
        tree.nomor_pohon = photo.import_tree_number
    elif photo.ocr_tree_number and not tree.nomor_pohon:
        tree.nomor_pohon = photo.ocr_tree_number

    if photo.ocr_notes and not tree.catatan:
        tree.catatan = photo.ocr_notes

    if conflicts:
        tree.konflik_metadata = True
        tree.catatan_konflik = "; ".join(conflicts)
        if tree.status_validasi not in ("Tervalidasi",):
            tree.status_validasi = "Perlu validasi"
