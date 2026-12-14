"""Modul validasi hasil identifikasi AI, riwayat validasi, dan bulk validation."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from database.models import TreeIndividual, ValidationHistory
from modules.taxonomy import match_species_reference


def validate_tree(
    session: Session,
    tree_id: str,
    action: str,
    new_local: Optional[str] = None,
    new_scientific: Optional[str] = None,
    new_genus: Optional[str] = None,
    new_family: Optional[str] = None,
    new_status: str = "Tervalidasi",
    validator_name: str = "Pengguna",
    notes: str = "",
) -> bool:
    """Simpan hasil validasi pengguna dan catat riwayatnya di ValidationHistory."""
    tree = session.query(TreeIndividual).filter(TreeIndividual.id == tree_id).first()
    if tree is None:
        return False

    old_sci = tree.nama_ilmiah or ""
    old_loc = tree.nama_lokal or ""
    old_status = tree.status_validasi or ""

    if new_scientific is not None:
        tree.nama_ilmiah = new_scientific.strip()
    if new_local is not None:
        tree.nama_lokal = new_local.strip()
    if new_genus is not None:
        tree.genus = new_genus.strip()
    elif new_scientific and not tree.genus:
        parts = new_scientific.strip().split()
        if parts:
            tree.genus = parts[0]
    if new_family is not None:
        tree.famili = new_family.strip()

    # Lengkapi dari referensi jika genus/famili masih kosong
    if tree.nama_ilmiah and (not tree.famili or not tree.nama_lokal):
        ref = match_species_reference(session, scientific_name=tree.nama_ilmiah, genus=tree.genus)
        if ref:
            if not tree.nama_lokal:
                tree.nama_lokal = ref.nama_lokal
            if not tree.genus:
                tree.genus = ref.genus
            if not tree.famili:
                tree.famili = ref.famili

    tree.status_validasi = new_status
    if new_status == "Tervalidasi":
        tree.konflik_identifikasi = False
        tree.tingkat_takson = (
            "Spesies"
            if tree.nama_ilmiah
            else ("Genus" if tree.genus else ("Famili" if tree.famili else "Belum teridentifikasi"))
        )
    elif new_status == "Tidak teridentifikasi":
        tree.tingkat_takson = "Belum teridentifikasi"

    if notes:
        tree.catatan = f"{tree.catatan}\n{notes}".strip() if tree.catatan else notes

    session.add(
        ValidationHistory(
            tree_id=tree.id,
            action=action,
            old_scientific=old_sci,
            new_scientific=tree.nama_ilmiah or "",
            old_local=old_loc,
            new_local=tree.nama_lokal or "",
            old_status=old_status,
            new_status=new_status,
            validator_name=validator_name,
            notes=notes,
        )
    )
    session.commit()
    return True


def select_alternative_candidate(
    session: Session,
    tree_id: str,
    candidate_index: int,
    validator_name: str = "Pengguna",
) -> bool:
    """Pilih kandidat alternatif ke-N dari daftar kandidat AI lalu validasi."""
    tree = session.query(TreeIndividual).filter(TreeIndividual.id == tree_id).first()
    if tree is None:
        return False
    cands = json.loads(tree.kandidat_alternatif_json or "[]")
    if not (0 <= candidate_index < len(cands)):
        return False
    chosen = cands[candidate_index]
    tree.skor_ai = chosen.get("score")
    return validate_tree(
        session=session,
        tree_id=tree_id,
        action=f"Pilih kandidat #{candidate_index + 1}",
        new_local=chosen.get("local_name", ""),
        new_scientific=chosen.get("scientific_name", ""),
        new_genus=chosen.get("genus", ""),
        new_family=chosen.get("family", ""),
        new_status="Tervalidasi",
        validator_name=validator_name,
    )


def preview_bulk_validation(
    session: Session,
    project_id: int,
    min_score: float = 85.0,
    nama_jalan: Optional[str] = None,
    exclude_conflicts: bool = True,
) -> List[TreeIndividual]:
    """Preview daftar pohon yang memenuhi syarat bulk validation."""
    q = session.query(TreeIndividual).filter(
        TreeIndividual.project_id == project_id,
        TreeIndividual.status_validasi.in_(["Identifikasi AI selesai", "Perlu validasi"]),
        TreeIndividual.skor_ai.isnot(None),
        TreeIndividual.skor_ai >= min_score,
    )
    if exclude_conflicts:
        q = q.filter(
            TreeIndividual.konflik_identifikasi == False,  # noqa: E712
            TreeIndividual.konflik_metadata == False,  # noqa: E712
        )
    if nama_jalan and nama_jalan != "Semua":
        q = q.filter(TreeIndividual.nama_jalan == nama_jalan)
    return q.order_by(TreeIndividual.skor_ai.desc()).all()


def apply_bulk_validation(
    session: Session,
    tree_ids: List[str],
    validator_name: str = "Pengguna",
) -> int:
    """Terapkan bulk validation ke daftar pohon yang sudah dikonfirmasi pengguna."""
    count = 0
    for tid in tree_ids:
        ok = validate_tree(
            session=session,
            tree_id=tid,
            action="Bulk Validasi",
            new_status="Tervalidasi",
            validator_name=validator_name,
        )
        if ok:
            count += 1
    return count
