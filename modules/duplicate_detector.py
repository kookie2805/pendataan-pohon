"""Deteksi kandidat duplikasi foto & penggabungan/pemisahan foto ke satu individu pohon."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

import imagehash
from sqlalchemy.orm import Session

from database.models import DuplicateCandidate, Photo, TreeIndividual
from utils.helpers import haversine_meters


def _parse_dt(dt_str: Optional[str]) -> Optional[datetime]:
    if not dt_str:
        return None
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(dt_str.strip(), fmt)
        except ValueError:
            continue
    return None


def _phash_distance(h1: str, h2: str) -> Optional[int]:
    if not h1 or not h2:
        return None
    try:
        return int(imagehash.hex_to_hash(h1) - imagehash.hex_to_hash(h2))
    except Exception:
        return None


def scan_duplicate_candidates(
    session: Session,
    project_id: int,
    max_phash_dist: int = 10,
    max_coord_dist_m: float = 4.0,
    max_time_diff_sec: float = 25.0,
    clear_pending: bool = True,
) -> Dict[str, int]:
    """
    Deteksi kandidat duplikasi berdasarkan kombinasi:
    - File hash (SHA-256)
    - Perceptual hash (pHash)
    - Kedekatan koordinat GPS
    - Kedekatan waktu pengambilan
    - Nomor pohon pada watermark
    TIDAK menghapus atau menggabungkan otomatis — semua masuk ke Duplicate Review.
    """
    if clear_pending:
        session.query(DuplicateCandidate).filter(
            DuplicateCandidate.project_id == project_id,
            DuplicateCandidate.status == "Belum diperiksa",
        ).delete()
        session.flush()

    photos = (
        session.query(Photo)
        .filter(Photo.project_id == project_id)
        .order_by(Photo.created_at.asc())
        .all()
    )

    existing_pairs = {
        tuple(sorted([c.photo_id_a, c.photo_id_b]))
        for c in session.query(DuplicateCandidate)
        .filter(DuplicateCandidate.project_id == project_id)
        .all()
    }

    counts = {
        "identik": 0,
        "satu_individu": 0,
        "kandidat_duplikat": 0,
        "jenis_sama_berbeda": 0,
    }

    n = len(photos)
    # 1. Cek cepat berdasarkan SHA-256 (O(n))
    by_sha: Dict[str, List[Photo]] = {}
    for p in photos:
        if p.sha256_hash:
            by_sha.setdefault(p.sha256_hash, []).append(p)

    for sha, grp in by_sha.items():
        if len(grp) < 2:
            continue
        for i in range(len(grp)):
            for j in range(i + 1, len(grp)):
                pair = tuple(sorted([grp[i].id, grp[j].id]))
                if pair in existing_pairs:
                    continue
                existing_pairs.add(pair)
                session.add(
                    DuplicateCandidate(
                        project_id=project_id,
                        photo_id_a=grp[i].id,
                        photo_id_b=grp[j].id,
                        category="identik",
                        phash_distance=0,
                        coord_distance_m=0.0,
                        time_diff_sec=0.0,
                        same_sha256=True,
                        status="Belum diperiksa",
                        notes="File foto identik (SHA-256 sama persis).",
                    )
                )
                counts["identik"] += 1

    # 2. Bandingkan pasangan dalam folder / urutan berdekatan agar tetap cepat pada ribuan foto
    dt_cache = {p.id: _parse_dt(p.exif_datetime) for p in photos}
    for i in range(n):
        pa = photos[i]
        # Batasi jendela perbandingan ke 120 foto terdekat dalam urutan bila data sangat besar
        upper = min(n, i + 120) if n > 500 else n
        for j in range(i + 1, upper):
            pb = photos[j]
            pair = tuple(sorted([pa.id, pb.id]))
            if pair in existing_pairs:
                continue

            p_dist = _phash_distance(pa.phash, pb.phash)
            lat_a = pa.import_lat or pa.exif_lat or pa.ocr_lat
            lon_a = pa.import_lon or pa.exif_lon or pa.ocr_lon
            lat_b = pb.import_lat or pb.exif_lat or pb.ocr_lat
            lon_b = pb.import_lon or pb.exif_lon or pb.ocr_lon
            c_dist = haversine_meters(lat_a, lon_a, lat_b, lon_b)

            t_diff = None
            if dt_cache[pa.id] and dt_cache[pb.id]:
                t_diff = abs((dt_cache[pb.id] - dt_cache[pa.id]).total_seconds())

            wm_a = (pa.import_tree_number or pa.ocr_tree_number or "").strip()
            wm_b = (pb.import_tree_number or pb.ocr_tree_number or "").strip()
            same_wm = bool(wm_a and wm_b and wm_a.lower() == wm_b.lower())

            category: Optional[str] = None
            reason = ""

            if same_wm:
                category = "satu_individu"
                reason = f"Nomor pohon watermark sama ({wm_a})."
            elif p_dist is not None and p_dist <= max_phash_dist:
                category = "kandidat_duplikat"
                reason = f"Kemiripan visual tinggi (pHash distance={p_dist})."
            elif (
                c_dist is not None
                and c_dist <= max_coord_dist_m
                and t_diff is not None
                and t_diff <= max_time_diff_sec
            ):
                category = "satu_individu"
                reason = (
                    f"Koordinat sangat dekat ({c_dist:.1f} m) & waktu berdekatan ({t_diff:.0f} detik) — "
                    "kemungkinan beberapa foto dari satu individu pohon."
                )

            if category:
                existing_pairs.add(pair)
                session.add(
                    DuplicateCandidate(
                        project_id=project_id,
                        photo_id_a=pa.id,
                        photo_id_b=pb.id,
                        category=category,
                        phash_distance=p_dist,
                        coord_distance_m=round(c_dist, 2) if c_dist is not None else None,
                        time_diff_sec=round(t_diff, 1) if t_diff is not None else None,
                        same_sha256=False,
                        same_watermark_no=same_wm,
                        status="Belum diperiksa",
                        notes=reason,
                    )
                )
                counts[category] += 1

    session.commit()
    return counts


def merge_photos_to_tree(
    session: Session,
    target_tree_id: str,
    photo_ids: List[str],
    remove_empty_source_trees: bool = True,
) -> Dict[str, Any]:
    """Gabungkan beberapa foto ke dalam satu individu pohon (mengurangi penghitungan ganda)."""
    target_tree = session.query(TreeIndividual).filter(TreeIndividual.id == target_tree_id).first()
    if target_tree is None:
        return {"ok": False, "message": "Individu pohon tujuan tidak ditemukan."}

    moved = 0
    source_tree_ids = set()
    for pid in photo_ids:
        ph = session.query(Photo).filter(Photo.id == pid).first()
        if ph is None or ph.tree_id == target_tree_id:
            continue
        if ph.tree_id:
            source_tree_ids.add(ph.tree_id)
        ph.tree_id = target_tree_id
        ph.is_primary = False
        moved += 1

    session.flush()

    removed_trees = 0
    if remove_empty_source_trees:
        for old_tid in source_tree_ids:
            rem = session.query(Photo).filter(Photo.tree_id == old_tid).count()
            if rem == 0:
                old_tree = session.query(TreeIndividual).filter(TreeIndividual.id == old_tid).first()
                if old_tree:
                    session.delete(old_tree)
                    removed_trees += 1

    session.commit()
    return {
        "ok": True,
        "moved_photos": moved,
        "removed_empty_trees": removed_trees,
    }


def split_photo_to_new_tree(session: Session, photo_id: str) -> Dict[str, Any]:
    """Pisahkan satu foto dari individu pohonnya menjadi individu pohon baru."""
    ph = session.query(Photo).filter(Photo.id == photo_id).first()
    if ph is None:
        return {"ok": False, "message": "Foto tidak ditemukan."}

    old_tree = (
        session.query(TreeIndividual).filter(TreeIndividual.id == ph.tree_id).first()
        if ph.tree_id
        else None
    )
    if old_tree:
        sibling_count = session.query(Photo).filter(Photo.tree_id == old_tree.id).count()
        if sibling_count <= 1:
            return {"ok": False, "message": "Foto ini sudah merupakan satu-satunya foto pada pohon tersebut."}

    new_tree = TreeIndividual(
        project_id=ph.project_id,
        location_id=old_tree.location_id if old_tree else None,
        nama_jalan=old_tree.nama_jalan if old_tree else "",
        sisi_trotoar=old_tree.sisi_trotoar if old_tree else "",
        segmen=old_tree.segmen if old_tree else "",
        latitude=ph.import_lat or ph.exif_lat or ph.ocr_lat,
        longitude=ph.import_lon or ph.exif_lon or ph.ocr_lon,
        sumber_koordinat="EXIF" if ph.exif_lat is not None else "",
        status_validasi="Belum diproses",
    )
    session.add(new_tree)
    session.flush()

    ph.tree_id = new_tree.id
    ph.is_primary = True
    session.commit()
    return {"ok": True, "new_tree_id": new_tree.id}
