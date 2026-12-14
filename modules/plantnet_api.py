"""Integrasi Pl@ntNet API v2 sebagai mesin utama identifikasi spesies pohon."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

from config.settings import (
    get_bool_setting,
    get_float_setting,
    get_int_setting,
    get_setting,
)
from modules.image_processor import prepare_image_for_external_api
from utils.helpers import get_logger

logger = get_logger("plantnet_api")

PLANTNET_BASE_URL = "https://my-api.plantnet.org/v2/identify"


class PlantNetError(Exception):
    """Error khusus Pl@ntNet API."""

    def __init__(self, message: str, status_code: Optional[int] = None, retryable: bool = False):
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable


def classify_confidence(score_pct: Optional[float]) -> str:
    """
    Klasifikasi penyaringan internal berdasarkan skor asli Pl@ntNet API (0-100%).
    Ambang batas dapat diubah pengguna di Settings.
    """
    if score_pct is None:
        return "Belum dapat dinilai"
    high = get_float_setting("CONFIDENCE_HIGH_THRESHOLD", 85.0)
    med = get_float_setting("CONFIDENCE_MEDIUM_THRESHOLD", 60.0)
    if score_pct >= high:
        return "Keyakinan tinggi"
    if score_pct >= med:
        return "Keyakinan sedang"
    return "Keyakinan rendah"


def identify_with_plantnet(
    image_paths: List[Path],
    organs: Optional[List[str]] = None,
    api_key: Optional[str] = None,
    project: Optional[str] = None,
    lang: str = "id",
    nb_results: int = 5,
    max_retries: int = 3,
    timeout: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Kirim 1 hingga 5 foto dari SATU individu pohon ke Pl@ntNet API v2.
    - Otomatis menggunakan salinan teroptimasi tanpa EXIF GPS & crop watermark.
    - Tidak pernah mengarang skor jika API tidak mengembalikan hasil.
    - Mendukung retry exponential backoff pada 429 / 5xx / timeout.
    """
    if get_bool_setting("OFFLINE_MODE", False):
        raise PlantNetError("Mode offline sedang aktif. Nonaktifkan di Settings untuk identifikasi online.")

    key = (api_key if api_key is not None else get_setting("PLANTNET_API_KEY", "")).strip()
    if not key:
        raise PlantNetError(
            "API key Pl@ntNet belum diisi. Masukkan melalui halaman Settings atau file .env.",
            status_code=401,
            retryable=False,
        )

    proj = (project or get_setting("PLANTNET_PROJECT", "all")).strip() or "all"
    req_timeout = timeout or get_int_setting("API_REQUEST_TIMEOUT", 30)

    selected_paths = [Path(p) for p in image_paths[:5] if Path(p).exists()]
    if not selected_paths:
        raise PlantNetError("Tidak ada file gambar valid untuk dikirim ke Pl@ntNet.")

    prepared_paths = [prepare_image_for_external_api(p) for p in selected_paths]
    organ_list = organs[: len(prepared_paths)] if organs else ["auto"] * len(prepared_paths)
    if len(organ_list) < len(prepared_paths):
        organ_list.extend(["auto"] * (len(prepared_paths) - len(organ_list)))

    url = f"{PLANTNET_BASE_URL}/{proj}"
    params = {
        "api-key": key,
        "lang": lang,
        "nb-results": nb_results,
    }

    last_exc: Optional[Exception] = None
    for attempt in range(max_retries):
        open_handles = []
        try:
            files = []
            for p_img, org in zip(prepared_paths, organ_list):
                fh = open(p_img, "rb")
                open_handles.append(fh)
                files.append(("images", (p_img.name, fh, "image/jpeg")))
                files.append(("organs", (None, org or "auto")))

            resp = requests.post(url, params=params, files=files, timeout=req_timeout)

            if resp.status_code == 200:
                payload = resp.json()
                return parse_plantnet_response(payload)

            if resp.status_code in (401, 403):
                raise PlantNetError(
                    "API key Pl@ntNet tidak valid atau tidak memiliki izin akses.",
                    status_code=resp.status_code,
                    retryable=False,
                )
            if resp.status_code == 404:
                # Pl@ntNet mengembalikan 404 bila spesies tidak ditemukan pada gambar
                return {
                    "status": "no_match",
                    "candidates": [],
                    "remaining_requests": None,
                    "raw": {"message": "Species not found (404)"},
                }
            if resp.status_code == 429:
                wait_s = min(60, 2 ** (attempt + 1))
                logger.warning("Pl@ntNet rate limit (429). Retry dalam %ss...", wait_s)
                last_exc = PlantNetError(
                    "Batas permintaan Pl@ntNet API tercapai (HTTP 429).",
                    status_code=429,
                    retryable=True,
                )
                time.sleep(wait_s)
                continue
            if resp.status_code >= 500:
                wait_s = 2 ** (attempt + 1)
                last_exc = PlantNetError(
                    f"Server Pl@ntNet bermasalah (HTTP {resp.status_code}).",
                    status_code=resp.status_code,
                    retryable=True,
                )
                time.sleep(wait_s)
                continue

            raise PlantNetError(
                f"Permintaan Pl@ntNet gagal (HTTP {resp.status_code}): {resp.text[:250]}",
                status_code=resp.status_code,
                retryable=False,
            )

        except requests.Timeout as exc:
            last_exc = PlantNetError(
                f"Timeout koneksi ke Pl@ntNet ({req_timeout}s).", retryable=True
            )
            time.sleep(2 ** (attempt + 1))
        except requests.ConnectionError:
            last_exc = PlantNetError(
                "Tidak dapat terhubung ke server Pl@ntNet. Periksa koneksi internet.",
                retryable=True,
            )
            time.sleep(2 ** (attempt + 1))
        finally:
            for fh in open_handles:
                try:
                    fh.close()
                except Exception:
                    pass

    if isinstance(last_exc, PlantNetError):
        raise last_exc
    raise PlantNetError("Gagal memproses identifikasi Pl@ntNet setelah beberapa percobaan.")


def parse_plantnet_response(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Ekstrak kandidat spesies dan skor asli (0-100%) dari respons JSON Pl@ntNet."""
    results = payload.get("results") or []
    candidates: List[Dict[str, Any]] = []

    for item in results[:5]:
        raw_score = item.get("score")
        score_pct = round(float(raw_score) * 100.0, 2) if raw_score is not None else None
        sp = item.get("species") or {}
        sci_no_author = sp.get("scientificNameWithoutAuthor") or sp.get("scientificName") or ""
        genus = (sp.get("genus") or {}).get("scientificNameWithoutAuthor") or (
            sp.get("genus") or {}
        ).get("scientificName") or ""
        family = (sp.get("family") or {}).get("scientificNameWithoutAuthor") or (
            sp.get("family") or {}
        ).get("scientificName") or ""
        common_names = sp.get("commonNames") or []

        candidates.append(
            {
                "scientific_name": sci_no_author,
                "scientific_name_full": sp.get("scientificName", sci_no_author),
                "common_names": common_names,
                "local_name": common_names[0] if common_names else "",
                "genus": genus,
                "family": family,
                "score": score_pct,
                "source": "Pl@ntNet API",
            }
        )

    return {
        "status": "success" if candidates else "no_match",
        "candidates": candidates,
        "remaining_requests": payload.get("remainingIdentificationRequests"),
        "version": payload.get("version"),
        "raw": payload,
    }


def test_plantnet_connection(api_key: Optional[str] = None) -> Tuple[bool, str]:
    """Uji format & konektivitas dasar API key Pl@ntNet tanpa membocorkan kunci."""
    key = (api_key if api_key is not None else get_setting("PLANTNET_API_KEY", "")).strip()
    if not key:
        return False, "API key Pl@ntNet belum diisi."
    try:
        r = requests.get(
            "https://my-api.plantnet.org/v2/projects",
            params={"api-key": key},
            timeout=15,
        )
        if r.status_code == 200:
            return True, "Koneksi Pl@ntNet API berhasil dan API key valid."
        if r.status_code in (401, 403):
            return False, "API key Pl@ntNet ditolak (tidak valid / kedaluwarsa)."
        return False, f"Respons Pl@ntNet tidak terduga (HTTP {r.status_code})."
    except Exception as exc:
        return False, f"Gagal menghubungi server Pl@ntNet: {exc}"
