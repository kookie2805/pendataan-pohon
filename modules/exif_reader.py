"""Ekstraksi metadata EXIF dan koordinat GPS dari foto survei tanpa mengubah file asli."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from PIL import ExifTags, Image

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except Exception:
    pass


def _to_float(val: Any) -> Optional[float]:
    try:
        if hasattr(val, "numerator") and hasattr(val, "denominator"):
            return float(val.numerator) / float(val.denominator) if val.denominator else None
        if isinstance(val, tuple) and len(val) == 2:
            return float(val[0]) / float(val[1]) if val[1] else None
        return float(val)
    except Exception:
        return None


def _dms_to_decimal(dms: Any, ref: Optional[str]) -> Optional[float]:
    if not dms or len(dms) < 3:
        return None
    d = _to_float(dms[0])
    m = _to_float(dms[1])
    s = _to_float(dms[2])
    if None in (d, m, s):
        return None
    decimal = d + (m / 60.0) + (s / 3600.0)
    if ref and str(ref).strip().upper() in ("S", "W"):
        decimal = -abs(decimal)
    return round(decimal, 7)


def parse_exif_datetime(raw: Optional[str]) -> Tuple[str, str]:
    """Konversi 'YYYY:MM:DD HH:MM:SS' menjadi (YYYY-MM-DD, HH:MM:SS)."""
    if not raw:
        return "", ""
    m = re.search(r"(\d{4})[:\-](\d{2})[:\-](\d{2})\s+(\d{2}:\d{2}:\d{2})", str(raw))
    if not m:
        return "", ""
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}", m.group(4)


def extract_exif_metadata(image_path: Path) -> Dict[str, Any]:
    """Baca EXIF & GPS dari file gambar secara read-only."""
    result: Dict[str, Any] = {
        "width": None,
        "height": None,
        "mime_type": "image/jpeg",
        "latitude": None,
        "longitude": None,
        "datetime_raw": "",
        "date": "",
        "time": "",
        "camera_make": "",
        "camera_model": "",
        "raw_exif": {},
    }

    try:
        with Image.open(image_path) as img:
            result["width"], result["height"] = img.size
            if img.format:
                result["mime_type"] = f"image/{img.format.lower()}"

            exif = img.getexif()
            if not exif:
                return result

            readable: Dict[str, Any] = {}
            for tag_id, val in exif.items():
                tag = ExifTags.TAGS.get(tag_id, str(tag_id))
                if tag in ("MakerNote", "UserComment") or isinstance(val, bytes):
                    continue
                readable[tag] = str(val)

            # Cek Sub-IFD Exif (0x8769) untuk DateTimeOriginal
            dt_raw = ""
            try:
                exif_ifd = exif.get_ifd(0x8769)
                for k, v in exif_ifd.items():
                    tname = ExifTags.TAGS.get(k, str(k))
                    if tname in ("DateTimeOriginal", "DateTimeDigitized") and v:
                        dt_raw = str(v)
                        readable[tname] = dt_raw
                        break
            except Exception:
                pass

            if not dt_raw:
                dt_raw = readable.get("DateTime", "")

            d_str, t_str = parse_exif_datetime(dt_raw)
            result["datetime_raw"] = dt_raw
            result["date"] = d_str
            result["time"] = t_str
            result["camera_make"] = readable.get("Make", "")
            result["camera_model"] = readable.get("Model", "")

            # Ekstraksi GPS IFD (0x8825)
            try:
                gps_ifd = exif.get_ifd(0x8825)
                if gps_ifd:
                    gps_named = {
                        ExifTags.GPSTAGS.get(k, str(k)): v for k, v in gps_ifd.items()
                    }
                    lat = _dms_to_decimal(
                        gps_named.get("GPSLatitude"), gps_named.get("GPSLatitudeRef")
                    )
                    lon = _dms_to_decimal(
                        gps_named.get("GPSLongitude"), gps_named.get("GPSLongitudeRef")
                    )
                    if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180:
                        if not (lat == 0.0 and lon == 0.0):
                            result["latitude"] = lat
                            result["longitude"] = lon
                            readable["GPSLatitudeDecimal"] = lat
                            readable["GPSLongitudeDecimal"] = lon
            except Exception:
                pass

            result["raw_exif"] = readable
    except Exception as exc:
        result["error"] = str(exc)

    return result


def exif_to_json(exif_data: Dict[str, Any]) -> str:
    try:
        return json.dumps(exif_data.get("raw_exif", {}), ensure_ascii=False)
    except Exception:
        return "{}"
