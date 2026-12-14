"""Modul penomoran pohon otomatis, preview renumbering, koreksi nomor ganda (78a/78b), riwayat & undo."""
from __future__ import annotations

import re
import uuid
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from database.models import NumberingHistory, Photo, TreeIndividual
from utils.helpers import make_location_code, natural_sort_key, side_to_code


def _tree_sort_key(tree: TreeIndividual, primary_photo: Optional[Photo]) -> Tuple:
    """
    Prioritas pengurutan survei:
    1. Nomor pohon pada watermark / data impor (bila tersedia)
    2. Urutan manual pengguna
    3. Waktu pengambilan foto (tanggal + jam survei atau EXIF)
    4. Natural sorting nama file
    """
    wm_or_imp = ""
    if primary_photo:
        wm_or_imp = primary_photo.import_tree_number or primary_photo.ocr_tree_number or ""
    if not wm_or_imp and tree.nomor_pohon:
        wm_or_imp = tree.nomor_pohon

    has_wm = 0 if wm_or_imp else 1
    has_manual = 0 if tree.manual_order is not None else 1
    manual_val = tree.manual_order if tree.manual_order is not None else 9999999

    dt_str = ""
    if tree.tanggal_survei:
        dt_str = f"{tree.tanggal_survei} {tree.jam_survei or '00:00:00'}"
    elif primary_photo and primary_photo.exif_datetime:
        dt_str = primary_photo.exif_datetime
    has_dt = 0 if dt_str else 1

    fname = primary_photo.file_name if primary_photo else (tree.kode_pohon or tree.id)
    return (
        has_wm,
        natural_sort_key(wm_or_imp) if wm_or_imp else [0],
        has_manual,
        manual_val,
        has_dt,
        dt_str,
        natural_sort_key(fname),
    )


def preview_auto_numbering(
    session: Session,
    project_id: int,
    mode: str = "per_side",
    city_prefix: str = "SMG",
    nama_jalan_filter: Optional[str] = None,
    sisi_filter: Optional[str] = None,
    start_number: int = 1,
) -> List[Dict[str, Any]]:
    """
    Hitung rencana penomoran baru TANPA mengubah database (untuk preview pengguna).
    Mode:
      - 'continuous': Penomoran berkelanjutan seluruh lokasi
      - 'per_street': Penomoran per ruas jalan
      - 'per_side': Penomoran per sisi trotoar
      - 'location_code': Penomoran berdasarkan kode lokasi (SMG-PND-KN-001)
    """
    q = session.query(TreeIndividual).filter(TreeIndividual.project_id == project_id)
    if nama_jalan_filter and nama_jalan_filter != "Semua":
        q = q.filter(TreeIndividual.nama_jalan == nama_jalan_filter)
    if sisi_filter and sisi_filter != "Semua":
        q = q.filter(TreeIndividual.sisi_trotoar == sisi_filter)

    trees = q.all()
    if not trees:
        return []

    # Ambil foto primer per pohon untuk pengurutan
    photo_map: Dict[str, Optional[Photo]] = {}
    for t in trees:
        ph = (
            session.query(Photo)
            .filter(Photo.tree_id == t.id)
            .order_by(Photo.is_primary.desc(), Photo.created_at.asc())
            .first()
        )
        photo_map[t.id] = ph

    # Kelompokkan sesuai mode
    groups: Dict[Tuple[str, str], List[TreeIndividual]] = {}
    for t in trees:
        jalan = t.nama_jalan or "Tanpa Ruas"
        sisi = t.sisi_trotoar or "Tanpa Sisi"
        if mode == "continuous":
            gkey = ("ALL", "ALL")
        elif mode == "per_street":
            gkey = (jalan, "ALL")
        else:
            gkey = (jalan, sisi)
        groups.setdefault(gkey, []).append(t)

    plan: List[Dict[str, Any]] = []
    for gkey in sorted(groups.keys()):
        g_trees = sorted(groups[gkey], key=lambda tr: _tree_sort_key(tr, photo_map.get(tr.id)))
        seq = start_number
        for t in g_trees:
            loc_code = make_location_code(t.nama_jalan or "LOK")
            s_code = side_to_code(t.sisi_trotoar)
            new_no = str(seq)
            new_urut = seq
            if mode == "continuous":
                new_code = f"{city_prefix}-{seq:04d}"
            elif mode == "per_street":
                new_code = f"{city_prefix}-{loc_code}-{seq:03d}"
            else:
                new_code = f"{city_prefix}-{loc_code}-{s_code}-{seq:03d}"

            plan.append(
                {
                    "tree_id": t.id,
                    "nama_jalan": t.nama_jalan,
                    "sisi_trotoar": t.sisi_trotoar,
                    "old_nomor_pohon": t.nomor_pohon,
                    "new_nomor_pohon": new_no,
                    "old_nomor_urut": t.nomor_urut,
                    "new_nomor_urut": new_urut,
                    "old_kode_pohon": t.kode_pohon,
                    "new_kode_pohon": new_code,
                    "file_name": photo_map[t.id].file_name if photo_map.get(t.id) else "",
                }
            )
            seq += 1

    return plan


def preview_fix_double_numbers(
    session: Session,
    project_id: int,
    nama_jalan_filter: Optional[str] = None,
    sisi_filter: Optional[str] = None,
    city_prefix: str = "SMG",
) -> List[Dict[str, Any]]:
    """
    Deteksi dan buat preview perbaikan nomor ganda seperti '78a' dan '78b'
    menjadi berurutan (78, 79) lalu menggeser nomor berikutnya secara otomatis.
    """
    q = session.query(TreeIndividual).filter(TreeIndividual.project_id == project_id)
    if nama_jalan_filter and nama_jalan_filter != "Semua":
        q = q.filter(TreeIndividual.nama_jalan == nama_jalan_filter)
    if sisi_filter and sisi_filter != "Semua":
        q = q.filter(TreeIndividual.sisi_trotoar == sisi_filter)

    trees = q.all()
    if not trees:
        return []

    # Kelompokkan per (nama_jalan, sisi_trotoar) agar nomor di jalan/sisi lain tidak tercampur
    groups: Dict[Tuple[str, str], List[TreeIndividual]] = {}
    for t in trees:
        groups.setdefault((t.nama_jalan or "", t.sisi_trotoar or ""), []).append(t)

    plan: List[Dict[str, Any]] = []
    for (jalan, sisi), g_trees in sorted(groups.items()):
        # Urutkan secara natural berdasarkan nomor_pohon (misal: 77, 78a, 78b, 79)
        g_sorted = sorted(
            g_trees,
            key=lambda tr: (
                0 if tr.nomor_pohon else 1,
                natural_sort_key(tr.nomor_pohon or str(tr.nomor_urut or "")),
            ),
        )
        # Cek apakah ada huruf akhiran (misal 78a) atau nomor duplikat
        seen = set()
        needs_fix = False
        for t in g_sorted:
            np_str = (t.nomor_pohon or "").strip()
            if re.search(r"\d+[a-zA-Z]+$", np_str) or (np_str and np_str in seen):
                needs_fix = True
                break
            if np_str:
                seen.add(np_str)

        if not needs_fix:
            continue

        # Mulai dari nomor awal grup (misal 1 atau angka pertama pada grup)
        first_num_m = re.match(r"(\d+)", (g_sorted[0].nomor_pohon or "1").strip())
        seq = int(first_num_m.group(1)) if first_num_m else 1
        loc_code = make_location_code(jalan or "LOK")
        s_code = side_to_code(sisi)

        for t in g_sorted:
            new_no = str(seq)
            new_code = f"{city_prefix}-{loc_code}-{s_code}-{seq:03d}"
            plan.append(
                {
                    "tree_id": t.id,
                    "nama_jalan": jalan,
                    "sisi_trotoar": sisi,
                    "old_nomor_pohon": t.nomor_pohon,
                    "new_nomor_pohon": new_no,
                    "old_nomor_urut": t.nomor_urut,
                    "new_nomor_urut": seq,
                    "old_kode_pohon": t.kode_pohon,
                    "new_kode_pohon": new_code,
                }
            )
            seq += 1

    return plan


def apply_numbering_plan(
    session: Session,
    project_id: int,
    plan: List[Dict[str, Any]],
    reason: str = "Penomoran otomatis",
) -> str:
    """Terapkan rencana penomoran ke database dan simpan riwayat untuk fitur Undo."""
    batch_uid = str(uuid.uuid4())
    for item in plan:
        tree = session.query(TreeIndividual).filter(TreeIndividual.id == item["tree_id"]).first()
        if tree is None:
            continue
        session.add(
            NumberingHistory(
                batch_uid=batch_uid,
                project_id=project_id,
                tree_id=tree.id,
                old_nomor_pohon=tree.nomor_pohon or "",
                new_nomor_pohon=item["new_nomor_pohon"],
                old_nomor_urut=tree.nomor_urut,
                new_nomor_urut=item["new_nomor_urut"],
                old_kode_pohon=tree.kode_pohon or "",
                new_kode_pohon=item["new_kode_pohon"],
                reason=reason,
            )
        )
        tree.nomor_pohon = item["new_nomor_pohon"]
        tree.nomor_urut = item["new_nomor_urut"]
        tree.kode_pohon = item["new_kode_pohon"]

    session.commit()
    return batch_uid


def undo_last_numbering(session: Session, project_id: int) -> Dict[str, Any]:
    """Batalkan perubahan penomoran terakhir (Undo) tanpa merusak relasi internal."""
    latest = (
        session.query(NumberingHistory)
        .filter(NumberingHistory.project_id == project_id)
        .order_by(NumberingHistory.created_at.desc(), NumberingHistory.id.desc())
        .first()
    )
    if latest is None:
        return {"ok": False, "message": "Belum ada riwayat penomoran yang dapat dibatalkan."}

    batch_uid = latest.batch_uid
    rows = (
        session.query(NumberingHistory)
        .filter(NumberingHistory.batch_uid == batch_uid)
        .all()
    )
    reverted = 0
    for r in rows:
        tree = session.query(TreeIndividual).filter(TreeIndividual.id == r.tree_id).first()
        if tree:
            tree.nomor_pohon = r.old_nomor_pohon
            tree.nomor_urut = r.old_nomor_urut
            tree.kode_pohon = r.old_kode_pohon
            reverted += 1
        session.delete(r)

    session.commit()
    return {
        "ok": True,
        "reverted": reverted,
        "message": f"Berhasil membatalkan penomoran terakhir ({reverted} pohon dikembalikan).",
    }
