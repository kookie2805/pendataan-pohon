"""Mesin Batch Processing AI Identification dengan concurrency, rate limiting, caching, checkpoint & resume."""
from __future__ import annotations

import hashlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy.orm import Session

from config.settings import get_int_setting
from database.db import get_session
from database.models import BatchJob, IdentificationResult, Photo, TreeIndividual
from modules.gemini_api import GeminiVisionError, identify_with_gemini
from modules.plantnet_api import PlantNetError, classify_confidence, identify_with_plantnet
from modules.taxonomy import match_species_reference
from utils.helpers import get_logger

logger = get_logger("batch_processor")


class RateLimiter:
    """Thread-safe rate limiter (maksimum N request per menit)."""

    def __init__(self, calls_per_minute: int = 30):
        self.interval = 60.0 / max(1, calls_per_minute)
        self._lock = threading.Lock()
        self._next_allowed = 0.0

    def acquire(self) -> None:
        with self._lock:
            now = time.monotonic()
            if now < self._next_allowed:
                sleep_s = self._next_allowed - now
                self._next_allowed += self.interval
            else:
                sleep_s = 0.0
                self._next_allowed = now + self.interval
        if sleep_s > 0:
            time.sleep(sleep_s)


def build_photo_hash_key(photos: List[Photo]) -> str:
    """Kunci cache unik berdasarkan himpunan foto milik satu individu pohon."""
    parts = sorted(
        (p.sha256_hash or p.original_path or p.id) for p in photos
    )
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def select_target_tree_ids(
    session: Session,
    project_id: int,
    mode: str = "unprocessed",
    nama_jalan: Optional[str] = None,
    relative_folder: Optional[str] = None,
    tree_ids: Optional[List[str]] = None,
) -> List[str]:
    """Pilih daftar ID individu pohon yang akan diproses."""
    q = session.query(TreeIndividual).filter(TreeIndividual.project_id == project_id)
    if tree_ids:
        q = q.filter(TreeIndividual.id.in_(tree_ids))
    else:
        if nama_jalan and nama_jalan != "Semua":
            q = q.filter(TreeIndividual.nama_jalan == nama_jalan)
        if mode == "unprocessed":
            q = q.filter(
                TreeIndividual.status_validasi.in_(
                    ["Belum diproses", "Gagal diproses", "Perlu identifikasi ulang", "Sedang diproses"]
                )
            )
        elif mode == "failed":
            q = q.filter(TreeIndividual.status_validasi == "Gagal diproses")

    trees = q.order_by(TreeIndividual.created_at.asc()).all()
    selected: List[str] = []
    for t in trees:
        photos = [p for p in t.photos if p.original_path and Path(p.original_path).exists()]
        if not photos:
            continue
        if relative_folder and relative_folder != "Semua":
            if not any(p.relative_folder == relative_folder for p in photos):
                continue
        selected.append(t.id)
    return selected


def estimate_batch_cost(
    session: Session,
    tree_ids: List[str],
    use_gemini: bool = False,
    force_reidentify: bool = False,
    rate_limit_per_min: Optional[int] = None,
    ai_mode: Optional[str] = None,
) -> Dict[str, Any]:
    """Estimasi jumlah request API, cache hits, dan durasi sebelum batch dimulai."""
    mode = ai_mode or ("plantnet_gemini" if use_gemini else "plantnet")
    rpm = rate_limit_per_min or get_int_setting("PLANTNET_RATE_LIMIT_PER_MIN", 30)
    cached_count = 0
    total_photos = 0
    cache_provider = "gemini" if mode == "gemini_only" else "plantnet"

    for tid in tree_ids:
        photos = session.query(Photo).filter(Photo.tree_id == tid).all()
        total_photos += len(photos)
        if not force_reidentify and photos:
            hkey = build_photo_hash_key(photos)
            hit = (
                session.query(IdentificationResult)
                .filter(
                    IdentificationResult.photo_hash_key == hkey,
                    IdentificationResult.provider == cache_provider,
                    IdentificationResult.status == "success",
                    IdentificationResult.is_mock_test == False,  # noqa: E712
                )
                .first()
            )
            if hit:
                cached_count += 1

    uncached = max(0, len(tree_ids) - cached_count)
    new_plantnet_calls = 0 if mode == "gemini_only" else uncached
    gemini_calls = uncached if mode in ("gemini_only", "plantnet_gemini") else 0
    total_primary_calls = uncached
    est_seconds = (total_primary_calls / max(1, rpm)) * 60.0

    return {
        "total_trees": len(tree_ids),
        "total_photos": total_photos,
        "cached_trees": cached_count,
        "plantnet_requests": new_plantnet_calls,
        "gemini_requests": gemini_calls,
        "estimated_seconds": round(est_seconds, 1),
        "rate_limit_per_min": rpm,
    }


def _mock_identify_response(photo_names: List[str]) -> Dict[str, Any]:
    """Respons mock khusus pengujian otomatis (ditandai is_mock_test=True)."""
    return {
        "status": "success",
        "remaining_requests": 499,
        "candidates": [
            {
                "scientific_name": "Pterocarpus indicus",
                "local_name": "Angsana",
                "genus": "Pterocarpus",
                "family": "Fabaceae",
                "score": 88.5,
                "source": "Mock Test (Pengujian)",
            },
            {
                "scientific_name": "Samanea saman",
                "local_name": "Trembesi",
                "genus": "Samanea",
                "family": "Fabaceae",
                "score": 7.2,
                "source": "Mock Test (Pengujian)",
            },
            {
                "scientific_name": "Swietenia macrophylla",
                "local_name": "Mahoni",
                "genus": "Swietenia",
                "family": "Meliaceae",
                "score": 4.3,
                "source": "Mock Test (Pengujian)",
            },
        ],
        "raw": {"mock": True, "files": photo_names},
    }


def _apply_identification_to_tree(
    session: Session,
    tree: TreeIndividual,
    candidates: List[Dict[str, Any]],
    source_label: str,
    gemini_result: Optional[Dict[str, Any]] = None,
    is_mock: bool = False,
) -> None:
    """Simpan hasil identifikasi ke record TreeIndividual dengan pencocokan referensi lokal."""
    # Lengkapi nama lokal dari database referensi Semarang (tanpa membatasi hasil AI!)
    enriched: List[Dict[str, Any]] = []
    for c in candidates[:5]:
        ref = match_species_reference(
            session, scientific_name=c.get("scientific_name"), genus=c.get("genus")
        )
        local_name = ref.nama_lokal if ref else (c.get("local_name") or "")
        genus = c.get("genus") or (ref.genus if ref else "")
        family = c.get("family") or (ref.famili if ref else "")
        enriched.append(
            {
                **c,
                "local_name": local_name,
                "genus": genus,
                "family": family,
            }
        )

    tree.kandidat_alternatif_json = json.dumps(enriched[:3], ensure_ascii=False)
    tree.sumber_identifikasi = source_label
    tree.is_mock_test = is_mock

    if enriched:
        top = enriched[0]
        tree.nama_ilmiah = top.get("scientific_name", "")
        tree.nama_lokal = top.get("local_name", "")
        tree.genus = top.get("genus", "")
        tree.famili = top.get("family", "")
        tree.skor_ai = top.get("score")  # Skor asli API (None jika tidak tersedia)
        tree.tingkat_keyakinan = classify_confidence(tree.skor_ai)
        if tree.nama_ilmiah:
            tree.tingkat_takson = "Spesies"
        elif tree.genus:
            tree.tingkat_takson = "Genus"
        elif tree.famili:
            tree.tingkat_takson = "Famili"
        else:
            tree.tingkat_takson = "Belum teridentifikasi"
    else:
        tree.skor_ai = None
        tree.tingkat_keyakinan = "Belum dapat dinilai"
        tree.tingkat_takson = "Belum teridentifikasi"

    # Cek Gemini tambahan & deteksi konflik Pl@ntNet vs Gemini
    if gemini_result and gemini_result.get("status") == "success":
        notes = gemini_result.get("karakteristik_visual", "")
        qual = gemini_result.get("penilaian_kualitatif", "")
        if notes:
            tree.karakteristik_visual = f"{notes} (Penilaian kualitatif Gemini: {qual})".strip()

        gem_sci = (gemini_result.get("nama_ilmiah") or "").strip().lower()
        pn_sci = (tree.nama_ilmiah or "").strip().lower()
        if gem_sci and pn_sci:
            # Bandingkan binomial (2 kata pertama)
            gem_bin = " ".join(gem_sci.split()[:2])
            pn_bin = " ".join(pn_sci.split()[:2])
            if gem_bin != pn_bin:
                tree.konflik_identifikasi = True
                conflict_msg = (
                    f"Konflik identifikasi: Pl@ntNet='{tree.nama_ilmiah}' vs "
                    f"Gemini='{gemini_result.get('nama_ilmiah')}'"
                )
                tree.catatan_konflik = (
                    f"{tree.catatan_konflik}; {conflict_msg}".strip("; ")
                )
        elif gem_sci and not pn_sci:
            # Jika hanya Gemini atau Pl@ntNet kosong: tampilkan saran Gemini TANPA skor numerik
            gem_raw_sci = gemini_result.get("nama_ilmiah", "")
            gem_raw_gen = gemini_result.get("genus", "")
            ref = match_species_reference(session, scientific_name=gem_raw_sci, genus=gem_raw_gen)
            tree.nama_ilmiah = gem_raw_sci
            tree.nama_lokal = (ref.nama_lokal if ref else "") or gemini_result.get("nama_lokal", "")
            tree.genus = gem_raw_gen or (ref.genus if ref else "")
            tree.famili = gemini_result.get("famili", "") or (ref.famili if ref else "")
            tree.tingkat_takson = gemini_result.get("tingkat_takson", "Belum teridentifikasi")
            tree.skor_ai = None
            tree.tingkat_keyakinan = "Belum dapat dinilai"

            # Susun kandidat alternatif tanpa skor numerik palsu
            gem_cands = [
                {
                    "scientific_name": tree.nama_ilmiah,
                    "local_name": tree.nama_lokal,
                    "genus": tree.genus,
                    "family": tree.famili,
                    "score": None,
                    "source": "Gemini Vision",
                }
            ]
            for alt in (gemini_result.get("kandidat_alternatif") or [])[:2]:
                alt_name = str(alt).strip()
                if not alt_name:
                    continue
                alt_ref = match_species_reference(session, scientific_name=alt_name)
                gem_cands.append(
                    {
                        "scientific_name": alt_name,
                        "local_name": alt_ref.nama_lokal if alt_ref else "",
                        "genus": alt_ref.genus if alt_ref else "",
                        "family": alt_ref.famili if alt_ref else "",
                        "score": None,
                        "source": "Gemini Vision",
                    }
                )
            tree.kandidat_alternatif_json = json.dumps(gem_cands[:3], ensure_ascii=False)

    # Status validasi awal (seluruh hasil AI tetap awal hingga divalidasi pengguna)
    if not tree.nama_ilmiah and not tree.genus and not tree.famili:
        tree.status_validasi = "Tidak teridentifikasi"
    elif tree.konflik_identifikasi or tree.konflik_metadata or tree.tingkat_keyakinan == "Keyakinan rendah":
        tree.status_validasi = "Perlu validasi"
    elif tree.skor_ai is None and "Gemini" in (source_label or ""):
        # Hasil Gemini-only tidak punya skor numerik, sehingga perlu validasi pengguna
        tree.status_validasi = "Perlu validasi"
    else:
        tree.status_validasi = "Identifikasi AI selesai"


def identify_single_tree(
    tree_id: str,
    use_gemini: bool = False,
    force_reidentify: bool = False,
    use_mock_test: bool = False,
    rate_limiter: Optional[RateLimiter] = None,
    db_path: Optional[Path] = None,
    ai_mode: Optional[str] = None,
) -> Dict[str, Any]:
    """Proses identifikasi satu individu pohon dan langsung simpan ke database."""
    mode = ai_mode or ("plantnet_gemini" if use_gemini else "plantnet")
    cache_provider = "gemini" if mode == "gemini_only" else "plantnet"

    with get_session(db_path) as session:
        tree = session.query(TreeIndividual).filter(TreeIndividual.id == tree_id).first()
        if tree is None:
            return {"tree_id": tree_id, "status": "failed", "error": "Pohon tidak ditemukan"}

        photos = [
            p
            for p in session.query(Photo).filter(Photo.tree_id == tree_id).all()
            if p.original_path and Path(p.original_path).exists()
        ]
        if not photos:
            tree.status_validasi = "Gagal diproses"
            return {"tree_id": tree_id, "status": "failed", "error": "Foto tidak ditemukan di disk"}

        hkey = build_photo_hash_key(photos)

        # 1. Cek cache (hindari kirim ulang foto sama ke API)
        if not force_reidentify and not use_mock_test:
            cached = (
                session.query(IdentificationResult)
                .filter(
                    IdentificationResult.photo_hash_key == hkey,
                    IdentificationResult.provider == cache_provider,
                    IdentificationResult.status == "success",
                    IdentificationResult.is_mock_test == False,  # noqa: E712
                )
                .order_by(IdentificationResult.created_at.desc())
                .first()
            )
            if cached:
                cands = json.loads(cached.candidates_json or "[]")
                if cache_provider == "gemini":
                    gem_cached = {
                        "status": "success",
                        "nama_ilmiah": cached.top1_scientific,
                        "nama_lokal": cached.top1_local,
                        "genus": cached.top1_genus,
                        "famili": cached.top1_family,
                        "karakteristik_visual": cached.morphological_notes,
                        "kandidat_alternatif": [c.get("scientific_name", "") for c in cands[1:3]],
                    }
                    _apply_identification_to_tree(
                        session, tree, [], source_label="Gemini Vision (Cache)", gemini_result=gem_cached, is_mock=False
                    )
                else:
                    _apply_identification_to_tree(
                        session, tree, cands, source_label="Pl@ntNet API (Cache)", is_mock=False
                    )
                for p in photos:
                    p.processing_status = "Selesai"
                return {
                    "tree_id": tree_id,
                    "status": "cached",
                    "api_calls": 0,
                    "remaining_requests": None,
                }

        tree.status_validasi = "Sedang diproses"
        photo_paths = [Path(p.original_path) for p in photos[:5]]
        organs = [p.organ_hint or "auto" for p in photos[:5]]

    # Panggil API di luar transaksi DB agar lock SQLite tetap singkat
    api_calls = 0
    remaining_requests = None
    gemini_res = None
    pn_res: Dict[str, Any] = {"candidates": [], "status": "success", "raw": {}}
    try:
        if use_mock_test:
            pn_res = _mock_identify_response([p.name for p in photo_paths])
            provider = "mock_test"
            source_label = "Mock Test (Pengujian)"
        elif mode == "gemini_only":
            if rate_limiter:
                rate_limiter.acquire()
            gemini_res = identify_with_gemini(photo_paths)
            api_calls += 1
            provider = "gemini"
            source_label = "Gemini Vision"
            pn_res = {
                "candidates": [],
                "status": "success" if gemini_res.get("nama_ilmiah") or gemini_res.get("genus") else "no_match",
                "raw": gemini_res,
            }
        else:
            if rate_limiter:
                rate_limiter.acquire()
            pn_res = identify_with_plantnet(photo_paths, organs=organs)
            api_calls += 1
            remaining_requests = pn_res.get("remaining_requests")
            provider = "plantnet"
            source_label = "Pl@ntNet API"

            if mode == "plantnet_gemini" or use_gemini:
                try:
                    gemini_res = identify_with_gemini(
                        photo_paths, plantnet_candidates=pn_res.get("candidates")
                    )
                    api_calls += 1
                    source_label = "Pl@ntNet + Gemini Vision"
                except GeminiVisionError as g_exc:
                    logger.warning("Gemini opsional gagal pada pohon %s: %s", tree_id, g_exc)

        candidates = pn_res.get("candidates") or []

        with get_session(db_path) as session:
            tree = session.query(TreeIndividual).filter(TreeIndividual.id == tree_id).first()
            if tree is None:
                return {"tree_id": tree_id, "status": "failed", "error": "Pohon hilang"}

            _apply_identification_to_tree(
                session=session,
                tree=tree,
                candidates=candidates,
                source_label=source_label,
                gemini_result=gemini_res,
                is_mock=use_mock_test,
            )

            saved_cands = json.loads(tree.kandidat_alternatif_json or "[]")
            top1 = saved_cands[0] if len(saved_cands) > 0 else {}
            top2 = saved_cands[1] if len(saved_cands) > 1 else {}
            top3 = saved_cands[2] if len(saved_cands) > 2 else {}

            rec = IdentificationResult(
                tree_id=tree_id,
                photo_hash_key=hkey,
                provider=provider,
                top1_scientific=tree.nama_ilmiah or top1.get("scientific_name", ""),
                top1_local=tree.nama_lokal,
                top1_genus=tree.genus,
                top1_family=tree.famili,
                top1_score=top1.get("score"),
                top2_scientific=top2.get("scientific_name", ""),
                top2_score=top2.get("score"),
                top3_scientific=top3.get("scientific_name", ""),
                top3_score=top3.get("score"),
                candidates_json=tree.kandidat_alternatif_json,
                morphological_notes=tree.karakteristik_visual,
                raw_response_json=json.dumps(pn_res.get("raw", {}), ensure_ascii=False)[:15000],
                is_mock_test=use_mock_test,
                status=pn_res.get("status", "success"),
                api_calls_used=api_calls,
            )
            session.add(rec)

            for p in session.query(Photo).filter(Photo.tree_id == tree_id).all():
                p.processing_status = "Selesai"
                p.error_message = ""

        return {
            "tree_id": tree_id,
            "status": "success",
            "api_calls": api_calls,
            "remaining_requests": remaining_requests,
        }

    except PlantNetError as exc:
        with get_session(db_path) as session:
            tree = session.query(TreeIndividual).filter(TreeIndividual.id == tree_id).first()
            if tree:
                tree.status_validasi = "Gagal diproses"
            for p in session.query(Photo).filter(Photo.tree_id == tree_id).all():
                p.processing_status = "Gagal"
                p.error_message = str(exc)
            session.add(
                IdentificationResult(
                    tree_id=tree_id,
                    photo_hash_key=hkey,
                    provider="plantnet",
                    status="failed",
                    error_message=str(exc),
                    api_calls_used=api_calls,
                )
            )
        return {
            "tree_id": tree_id,
            "status": "failed",
            "error": str(exc),
            "fatal": exc.status_code in (401, 403),
            "api_calls": api_calls,
        }
    except Exception as exc:
        logger.exception("Error tidak terduga saat identifikasi pohon %s", tree_id)
        with get_session(db_path) as session:
            tree = session.query(TreeIndividual).filter(TreeIndividual.id == tree_id).first()
            if tree:
                tree.status_validasi = "Gagal diproses"
            for p in session.query(Photo).filter(Photo.tree_id == tree_id).all():
                p.processing_status = "Gagal"
                p.error_message = str(exc)
        return {"tree_id": tree_id, "status": "failed", "error": str(exc), "api_calls": api_calls}


def run_batch_identification(
    project_id: int,
    tree_ids: List[str],
    concurrency: Optional[int] = None,
    rate_limit_per_min: Optional[int] = None,
    use_gemini: bool = False,
    force_reidentify: bool = False,
    use_mock_test: bool = False,
    stop_event: Optional[threading.Event] = None,
    progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    resume_job_id: Optional[str] = None,
    db_path: Optional[Path] = None,
    ai_mode: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Jalankan batch processing dengan persistent BatchJob checkpoint, concurrency,
    rate limiting, real-time saving, dan dukungan stop/resume.
    """
    mode = ai_mode or ("plantnet_gemini" if use_gemini else "plantnet")
    workers = max(1, min(8, concurrency or get_int_setting("BATCH_CONCURRENCY", 2)))
    rpm = rate_limit_per_min or get_int_setting("PLANTNET_RATE_LIMIT_PER_MIN", 30)
    limiter = RateLimiter(rpm)
    t_start = time.monotonic()

    with get_session(db_path) as session:
        if resume_job_id:
            job = session.query(BatchJob).filter(BatchJob.id == resume_job_id).first()
        else:
            job = None
        if job is None:
            job = BatchJob(
                project_id=project_id,
                job_type="ai_identification",
                status="running",
                total_items=len(tree_ids),
                config_json=json.dumps(
                    {
                        "concurrency": workers,
                        "rate_limit_per_min": rpm,
                        "use_gemini": use_gemini,
                        "ai_mode": mode,
                        "force_reidentify": force_reidentify,
                        "use_mock_test": use_mock_test,
                        "remaining_tree_ids": tree_ids,
                    }
                ),
            )
            session.add(job)
            session.flush()
            job_id = job.id
        else:
            job.status = "running"
            job_id = job.id

    stats = {
        "job_id": job_id,
        "total": len(tree_ids),
        "processed": 0,
        "success": 0,
        "failed": 0,
        "cached": 0,
        "api_requests": 0,
        "remaining_quota": None,
        "elapsed_sec": 0.0,
        "eta_sec": 0.0,
        "status": "running",
        "last_error": "",
    }

    pending_ids = list(tree_ids)
    completed_ids: set = set()
    aborted_fatal = False

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {}
        idx = 0

        # Submit bertahap agar tombol Stop segera merespons tanpa menunggu antrean ribuan item
        def _submit_next():
            nonlocal idx
            while idx < len(pending_ids) and len(futures) < workers * 2:
                if stop_event and stop_event.is_set():
                    break
                tid = pending_ids[idx]
                idx += 1
                fut = executor.submit(
                    identify_single_tree,
                    tid,
                    use_gemini,
                    force_reidentify,
                    use_mock_test,
                    limiter,
                    db_path,
                    mode,
                )
                futures[fut] = tid

        _submit_next()

        while futures:
            done_iter = as_completed(list(futures.keys()))
            for fut in done_iter:
                tid = futures.pop(fut)
                res = fut.result()
                completed_ids.add(tid)

                stats["processed"] += 1
                stats["api_requests"] += res.get("api_calls", 0)
                if res.get("remaining_requests") is not None:
                    stats["remaining_quota"] = res.get("remaining_requests")

                if res["status"] == "success":
                    stats["success"] += 1
                elif res["status"] == "cached":
                    stats["cached"] += 1
                    stats["success"] += 1
                else:
                    stats["failed"] += 1
                    stats["last_error"] = res.get("error", "")
                    if res.get("fatal"):
                        aborted_fatal = True
                        if stop_event:
                            stop_event.set()

                elapsed = max(0.01, time.monotonic() - t_start)
                rate = stats["processed"] / elapsed
                remaining_n = max(0, stats["total"] - stats["processed"])
                stats["elapsed_sec"] = round(elapsed, 1)
                stats["eta_sec"] = round(remaining_n / rate, 1) if rate > 0 else 0.0

                # Checkpoint ke database
                with get_session(db_path) as session:
                    job = session.query(BatchJob).filter(BatchJob.id == job_id).first()
                    if job:
                        job.processed_items = stats["processed"]
                        job.success_items = stats["success"]
                        job.failed_items = stats["failed"]
                        job.skipped_cached_items = stats["cached"]
                        job.api_requests_used = stats["api_requests"]
                        job.last_error = stats["last_error"]
                        cfg = json.loads(job.config_json or "{}")
                        cfg["remaining_tree_ids"] = [
                            x for x in pending_ids if x not in completed_ids
                        ]
                        job.config_json = json.dumps(cfg)

                if progress_callback:
                    progress_callback(dict(stats))

                if not (stop_event and stop_event.is_set()) and not aborted_fatal:
                    _submit_next()
                break

    final_status = "completed"
    if aborted_fatal:
        final_status = "failed"
    elif stop_event and stop_event.is_set() and stats["processed"] < stats["total"]:
        final_status = "paused"

    stats["status"] = final_status
    with get_session(db_path) as session:
        job = session.query(BatchJob).filter(BatchJob.id == job_id).first()
        if job:
            job.status = final_status
            if final_status in ("completed", "failed"):
                job.finished_at = datetime.now(timezone.utc)

    return stats
