"""Integrasi opsional Gemini Vision API (google-genai) untuk analisis morfologi & pembanding kandidat spesies."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image

from config.settings import get_bool_setting, get_setting
from modules.image_processor import prepare_image_for_external_api
from utils.helpers import get_logger

logger = get_logger("gemini_api")


class GeminiVisionError(Exception):
    pass


def identify_with_gemini(
    image_paths: List[Path],
    plantnet_candidates: Optional[List[Dict[str, Any]]] = None,
    api_key: Optional[str] = None,
    model_name: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Analisis morfologi pohon (tajuk, daun, percabangan, batang, kulit batang, bunga, buah)
    dan perbandingan kandidat spesies menggunakan Google Gen AI SDK (google-genai).
    Catatan: Gemini memberikan penilaian kualitatif, BUKAN skor probabilitas Pl@ntNet.
    """
    if get_bool_setting("OFFLINE_MODE", False):
        raise GeminiVisionError("Mode offline sedang aktif.")

    key = (api_key if api_key is not None else get_setting("GEMINI_API_KEY", "")).strip()
    if not key:
        raise GeminiVisionError("API key Gemini belum diisi (bersifat opsional).")

    model = (model_name or get_setting("GEMINI_MODEL", "gemini-2.5-flash")).strip() or "gemini-2.5-flash"

    try:
        from google import genai
    except Exception as exc:
        raise GeminiVisionError(f"Library google-genai tidak tersedia: {exc}")

    prepared = [prepare_image_for_external_api(Path(p)) for p in image_paths[:4] if Path(p).exists()]
    if not prepared:
        raise GeminiVisionError("Tidak ada gambar valid untuk dianalisis Gemini.")

    cand_text = ""
    if plantnet_candidates:
        lines = [
            f"- {c.get('scientific_name')} (skor Pl@ntNet: {c.get('score')}%)"
            for c in plantnet_candidates[:3]
        ]
        cand_text = "\nKandidat dari Pl@ntNet API:\n" + "\n".join(lines)

    prompt = (
        "Anda adalah ahli botani dan dendrologi pohon perkotaan Indonesia (khususnya Jawa Tengah / Semarang).\n"
        "Analisis foto pohon berikut berdasarkan morfologi yang benar-benar terlihat: "
        "bentuk tajuk, bentuk daun, percabangan, batang, kulit batang, bunga, dan buah.\n"
        f"{cand_text}\n\n"
        "ATURAN KETAT:\n"
        "1. Jangan mengarang skor persentase numerik.\n"
        "2. Jika tidak yakin hingga tingkat spesies, sebutkan tingkat genus atau famili atau 'Belum teridentifikasi'.\n"
        "3. Balas HANYA dalam format JSON valid tanpa markdown dengan kunci berikut:\n"
        "{\n"
        '  "nama_lokal": "",\n'
        '  "nama_ilmiah": "",\n'
        '  "genus": "",\n'
        '  "famili": "",\n'
        '  "tingkat_takson": "Spesies | Genus | Famili | Belum teridentifikasi",\n'
        '  "penilaian_kualitatif": "Tinggi | Sedang | Rendah | Tidak yakin",\n'
        '  "karakteristik_visual": "uraian singkat morfologi yang terlihat pada foto",\n'
        '  "kandidat_alternatif": ["Spesies 2", "Spesies 3"]\n'
        "}"
    )

    fallback_models = [model]
    for fb in ("gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash"):
        if fb not in fallback_models:
            fallback_models.append(fb)

    client = genai.Client(api_key=key)
    raw_text = ""
    used_model = model
    last_exc: Optional[Exception] = None

    for candidate_model in fallback_models:
        for attempt in range(2):
            images = [Image.open(p) for p in prepared]
            try:
                resp = client.models.generate_content(
                    model=candidate_model,
                    contents=[*images, prompt],
                )
                raw_text = (resp.text or "").strip()
                used_model = candidate_model
                last_exc = None
                break
            except Exception as exc:
                last_exc = exc
                msg = str(exc).lower()
                if any(k in msg for k in ("429", "resource_exhausted", "rate", "timeout", "503", "unavailable", "high demand", "500")):
                    import time

                    time.sleep(1.5 * (attempt + 1))
                    continue
                break
            finally:
                for im in images:
                    try:
                        im.close()
                    except Exception:
                        pass
        if last_exc is None:
            break
        # Jika error bukan 503/unavailable/429/404 (misal API key invalid 401/403), jangan coba model lain
        if not any(
            k in str(last_exc).lower()
            for k in ("503", "unavailable", "high demand", "429", "resource_exhausted", "500", "404", "not_found")
        ):
            break

    if last_exc is not None:
        raise GeminiVisionError(f"Gagal memanggil Gemini Vision API: {last_exc}")

    parsed = _parse_gemini_json(raw_text)
    parsed["raw_text"] = raw_text
    parsed["model"] = used_model
    parsed["status"] = "success"
    return parsed


def _parse_gemini_json(raw_text: str) -> Dict[str, Any]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text.strip(), flags=re.I | re.S)
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {
        "nama_lokal": "",
        "nama_ilmiah": "",
        "genus": "",
        "famili": "",
        "tingkat_takson": "Belum teridentifikasi",
        "penilaian_kualitatif": "Tidak yakin",
        "karakteristik_visual": raw_text[:600],
        "kandidat_alternatif": [],
    }


def test_gemini_connection(api_key: Optional[str] = None) -> Tuple[bool, str]:
    key = (api_key if api_key is not None else get_setting("GEMINI_API_KEY", "")).strip()
    if not key:
        return False, "API key Gemini belum diisi."
    try:
        from google import genai

        client = genai.Client(api_key=key)
        model = get_setting("GEMINI_MODEL", "gemini-2.5-flash") or "gemini-2.5-flash"
        candidates = [model] + [
            m for m in ("gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash") if m != model
        ]
        last_err = None
        for m in candidates:
            try:
                resp = client.models.generate_content(model=m, contents="Balas singkat: OK")
                if resp and resp.text:
                    if m == model:
                        return True, f"Koneksi Gemini Vision ({m}) berhasil."
                    return True, f"Koneksi berhasil (model {model} tidak tersedia/sibuk, otomatis fallback ke {m})."
            except Exception as exc:
                last_err = exc
                if any(
                    k in str(exc).lower()
                    for k in ("503", "unavailable", "high demand", "429", "404", "not_found")
                ):
                    continue
                return False, f"Gagal terhubung ke Gemini API: {exc}"
        return False, f"Gagal terhubung ke Gemini API (server sedang sibuk): {last_err}"
    except Exception as exc:
        return False, f"Gagal terhubung ke Gemini API: {exc}"
