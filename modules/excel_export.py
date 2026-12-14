"""Ekspor Excel profesional 8 sheet (OpenPyXL) + pemetaan ke template Excel survei milik pengguna."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import openpyxl
from openpyxl.drawing.image import Image as XLImage
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session

from config.settings import EXPORTS_DIR, ensure_directories
from database.models import (
    IdentificationResult,
    Photo,
    Project,
    TreeIndividual,
    ValidationHistory,
)
from utils.helpers import natural_sort_key

HEADER_FILL = PatternFill(start_color="1B4332", end_color="1B4332", fill_type="solid")
SUBHEADER_FILL = PatternFill(start_color="D8F3DC", end_color="D8F3DC", fill_type="solid")
ZEBRA_FILL = PatternFill(start_color="F8F9FA", end_color="F8F9FA", fill_type="solid")
WARN_FILL = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
OK_FILL = PatternFill(start_color="D1FAE5", end_color="D1FAE5", fill_type="solid")
BAD_FILL = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")

HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
BOLD_FONT = Font(name="Calibri", size=10, bold=True, color="111827")
REGULAR_FONT = Font(name="Calibri", size=10, color="111827")
ITALIC_FONT = Font(name="Calibri", size=10, italic=True, color="111827")

THIN_BORDER = Border(
    left=Side(style="thin", color="D1D5DB"),
    right=Side(style="thin", color="D1D5DB"),
    top=Side(style="thin", color="D1D5DB"),
    bottom=Side(style="thin", color="D1D5DB"),
)


def _style_sheet(ws, col_widths: Optional[Dict[int, int]] = None, freeze_cell: str = "A2") -> None:
    ws.freeze_panes = freeze_cell
    if ws.max_row >= 1 and ws.max_column >= 1:
        ws.auto_filter.ref = f"A1:{get_column_letter(ws.max_column)}{ws.max_row}"

    for cell in ws[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER
    ws.row_dimensions[1].height = 28

    for r_idx in range(2, ws.max_row + 1):
        for c_idx in range(1, ws.max_column + 1):
            cell = ws.cell(row=r_idx, column=c_idx)
            if cell.font == Font():
                cell.font = REGULAR_FONT
            cell.border = THIN_BORDER
            if r_idx % 2 == 1 and cell.fill.fill_type is None:
                cell.fill = ZEBRA_FILL

    # Lebar kolom otomatis atau sesuai peta lebar
    for c_idx in range(1, ws.max_column + 1):
        col_letter = get_column_letter(c_idx)
        if col_widths and c_idx in col_widths:
            ws.column_dimensions[col_letter].width = col_widths[c_idx]
        else:
            max_len = 10
            for r_idx in range(1, min(ws.max_row + 1, 300)):
                val = ws.cell(row=r_idx, column=c_idx).value
                if val is not None and not str(val).startswith("="):
                    max_len = max(max_len, min(42, len(str(val)) + 3))
            ws.column_dimensions[col_letter].width = max_len


def _query_trees(
    session: Session,
    project_id: int,
    nama_jalan: Optional[str] = None,
    status_filter: Optional[str] = None,
    exclude_mock: bool = True,
) -> List[TreeIndividual]:
    q = session.query(TreeIndividual).filter(TreeIndividual.project_id == project_id)
    if exclude_mock:
        q = q.filter(TreeIndividual.is_mock_test == False)  # noqa: E712
    if nama_jalan and nama_jalan != "Semua":
        q = q.filter(TreeIndividual.nama_jalan == nama_jalan)
    if status_filter and status_filter != "Semua":
        q = q.filter(TreeIndividual.status_validasi == status_filter)
    trees = q.all()
    trees.sort(
        key=lambda t: (
            t.nama_jalan or "",
            t.sisi_trotoar or "",
            t.nomor_urut if t.nomor_urut is not None else 999999,
            natural_sort_key(t.nomor_pohon or t.kode_pohon or t.id),
        )
    )
    return trees


def export_inventory_excel(
    session: Session,
    project_id: int,
    output_path: Optional[Path] = None,
    include_thumbnails: bool = False,
    nama_jalan_filter: Optional[str] = None,
    status_filter: Optional[str] = None,
    exclude_mock: bool = True,
) -> Path:
    """
    Hasilkan workbook Excel profesional 8 sheet berbasis individu pohon unik.
    """
    ensure_directories()
    project = session.query(Project).filter(Project.id == project_id).first()
    proj_name = project.name if project else f"Proyek_{project_id}"

    trees = _query_trees(
        session,
        project_id,
        nama_jalan=nama_jalan_filter,
        status_filter=status_filter,
        exclude_mock=exclude_mock,
    )

    if output_path is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        suffix = "parsial" if (nama_jalan_filter and nama_jalan_filter != "Semua") else "lengkap"
        output_path = EXPORTS_DIR / f"Inventarisasi_Pohon_Semarang_{suffix}_{ts}.xlsx"
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Peta foto per individu pohon
    photos_by_tree: Dict[str, List[Photo]] = {}
    for p in session.query(Photo).filter(Photo.project_id == project_id).all():
        if p.tree_id:
            photos_by_tree.setdefault(p.tree_id, []).append(p)

    wb = openpyxl.Workbook()

    # =========================================================================
    # SHEET 1 — Inventarisasi Pohon
    # =========================================================================
    ws1 = wb.active
    ws1.title = "Inventarisasi Pohon"
    headers_1 = [
        "ID Internal",
        "Nomor Pohon",
        "Nomor Urut",
        "Kode Pohon",
        "Nama Proyek",
        "Kecamatan",
        "Kelurahan",
        "Nama Jalan",
        "Segmen",
        "Sisi Trotoar",
        "Nama Lokal",
        "Nama Ilmiah",
        "Genus",
        "Famili",
        "Latitude",
        "Longitude",
        "Sumber Koordinat",
        "Tanggal Survei",
        "Jam Survei",
        "Skor AI (%)",
        "Tingkat Keyakinan",
        "Kandidat Alternatif",
        "Kondisi Pohon",
        "Diameter Batang (cm)",
        "Tinggi Pohon (m)",
        "Lebar Tajuk (m)",
        "Nama Surveyor",
        "Jumlah Foto",
        "Nama File Foto",
        "Status Validasi",
        "Catatan",
    ]
    ws1.append(headers_1)

    for t in trees:
        t_photos = photos_by_tree.get(t.id, [])
        cands = json.loads(t.kandidat_alternatif_json or "[]")
        alt_str = "; ".join(
            f"{c.get('scientific_name', '')} ({c.get('score')}%)"
            if c.get("score") is not None
            else str(c.get("scientific_name", ""))
            for c in cands[1:3]
        )
        ws1.append(
            [
                t.id,
                t.nomor_pohon or "",
                t.nomor_urut,
                t.kode_pohon or "",
                proj_name,
                t.kecamatan or "",
                t.kelurahan or "",
                t.nama_jalan or "",
                t.segmen or "",
                t.sisi_trotoar or "",
                t.nama_lokal or "",
                t.nama_ilmiah or "",
                t.genus or "",
                t.famili or "",
                round(t.latitude, 7) if t.latitude is not None else None,
                round(t.longitude, 7) if t.longitude is not None else None,
                t.sumber_koordinat or "",
                t.tanggal_survei or "",
                t.jam_survei or "",
                round(t.skor_ai, 2) if t.skor_ai is not None else None,
                t.tingkat_keyakinan or "",
                alt_str,
                t.kondisi_pohon or "",
                t.diameter_batang,
                t.tinggi_pohon,
                t.lebar_tajuk,
                t.nama_surveyor or "",
                len(t_photos),
                ", ".join(p.file_name for p in t_photos),
                t.status_validasi or "",
                t.catatan or "",
            ]
        )
        r = ws1.max_row
        ws1.cell(r, 12).font = ITALIC_FONT  # Nama ilmiah miring
        if t.latitude is not None:
            ws1.cell(r, 15).number_format = "0.000000"
        if t.longitude is not None:
            ws1.cell(r, 16).number_format = "0.000000"
        if t.skor_ai is not None:
            ws1.cell(r, 20).number_format = "0.00"

    if ws1.max_row >= 2:
        score_range = f"T2:T{ws1.max_row}"
        ws1.conditional_formatting.add(
            score_range,
            CellIsRule(operator="greaterThanOrEqual", formula=["85"], fill=OK_FILL),
        )
        ws1.conditional_formatting.add(
            score_range,
            CellIsRule(operator="between", formula=["60", "84.99"], fill=WARN_FILL),
        )
        ws1.conditional_formatting.add(
            score_range,
            CellIsRule(operator="lessThan", formula=["60"], fill=BAD_FILL),
        )
    _style_sheet(ws1)

    # =========================================================================
    # SHEET 2 — Rekapitulasi Jenis (dihitung dari individu pohon unik!)
    # =========================================================================
    ws2 = wb.create_sheet("Rekapitulasi Jenis")
    ws2.append(["No", "Nama Lokal", "Nama Ilmiah", "Famili", "Jumlah Individu", "Persentase"])
    species_counts: Dict[tuple, int] = {}
    for t in trees:
        key = (
            t.nama_lokal or "Belum teridentifikasi",
            t.nama_ilmiah or "-",
            t.famili or "-",
        )
        species_counts[key] = species_counts.get(key, 0) + 1

    sorted_sp = sorted(species_counts.items(), key=lambda x: (-x[1], x[0][0]))
    total_row_s2 = len(sorted_sp) + 2
    for idx, ((lok, ilm, fam), cnt) in enumerate(sorted_sp, start=1):
        r = idx + 1
        ws2.append([idx, lok, ilm, fam, cnt, f"=E{r}/$E${total_row_s2}" if sorted_sp else 0])
        ws2.cell(r, 3).font = ITALIC_FONT
        ws2.cell(r, 5).number_format = "#,##0"
        ws2.cell(r, 6).number_format = "0.00%"

    if sorted_sp:
        ws2.append(["", "TOTAL INDIVIDU POHON", "", "", f"=SUM(E2:E{total_row_s2 - 1})", f"=SUM(F2:F{total_row_s2 - 1})"])
        for c in range(1, 7):
            ws2.cell(total_row_s2, c).font = BOLD_FONT
            ws2.cell(total_row_s2, c).fill = SUBHEADER_FILL
        ws2.cell(total_row_s2, 5).number_format = "#,##0"
        ws2.cell(total_row_s2, 6).number_format = "0.00%"
    _style_sheet(ws2)

    # =========================================================================
    # SHEET 3 — Rekapitulasi Lokasi
    # =========================================================================
    ws3 = wb.create_sheet("Rekapitulasi Lokasi")
    ws3.append(
        [
            "Nama Jalan / Lokasi",
            "Trotoar Kanan",
            "Trotoar Kiri",
            "Median Jalan",
            "Lokasi Lainnya",
            "Total Pohon",
            "Jumlah Jenis",
        ]
    )
    loc_stats: Dict[str, Dict] = {}
    for t in trees:
        jl = t.nama_jalan or "Belum Ditetapkan"
        st = loc_stats.setdefault(
            jl, {"kanan": 0, "kiri": 0, "median": 0, "lain": 0, "species": set()}
        )
        if t.sisi_trotoar == "Trotoar kanan":
            st["kanan"] += 1
        elif t.sisi_trotoar == "Trotoar kiri":
            st["kiri"] += 1
        elif t.sisi_trotoar == "Median jalan":
            st["median"] += 1
        else:
            st["lain"] += 1
        if t.nama_ilmiah or t.nama_lokal:
            st["species"].add(t.nama_ilmiah or t.nama_lokal)

    for jl in sorted(loc_stats.keys()):
        st = loc_stats[jl]
        r = ws3.max_row + 1
        ws3.append(
            [
                jl,
                st["kanan"],
                st["kiri"],
                st["median"],
                st["lain"],
                f"=SUM(B{r}:E{r})",
                len(st["species"]),
            ]
        )
    if loc_stats:
        last_r = ws3.max_row
        tot_r = last_r + 1
        ws3.append(
            [
                "TOTAL",
                f"=SUM(B2:B{last_r})",
                f"=SUM(C2:C{last_r})",
                f"=SUM(D2:D{last_r})",
                f"=SUM(E2:E{last_r})",
                f"=SUM(F2:F{last_r})",
                len(species_counts),
            ]
        )
        for c in range(1, 8):
            ws3.cell(tot_r, c).font = BOLD_FONT
            ws3.cell(tot_r, c).fill = SUBHEADER_FILL
    _style_sheet(ws3)

    # =========================================================================
    # SHEET 4 — Matriks Jenis Pohon per Lokasi
    # =========================================================================
    ws4 = wb.create_sheet("Matriks Jenis per Lokasi")
    locations_sorted = sorted(loc_stats.keys())
    ws4.append(["Jenis Pohon (Lokal / Ilmiah)", *locations_sorted, "Total"])
    matrix: Dict[str, Dict[str, int]] = {}
    for t in trees:
        sp_label = (
            f"{t.nama_lokal} ({t.nama_ilmiah})"
            if t.nama_lokal and t.nama_ilmiah
            else (t.nama_lokal or t.nama_ilmiah or "Belum teridentifikasi")
        )
        jl = t.nama_jalan or "Belum Ditetapkan"
        matrix.setdefault(sp_label, {})
        matrix[sp_label][jl] = matrix[sp_label].get(jl, 0) + 1

    for sp_label in sorted(matrix.keys()):
        r = ws4.max_row + 1
        row_vals = [matrix[sp_label].get(jl, 0) for jl in locations_sorted]
        end_col = get_column_letter(len(locations_sorted) + 1)
        total_formula = f"=SUM(B{r}:{end_col}{r})" if locations_sorted else 0
        ws4.append([sp_label, *row_vals, total_formula])
    _style_sheet(ws4)

    # =========================================================================
    # SHEET 5 — Data Perlu Validasi
    # =========================================================================
    ws5 = wb.create_sheet("Data Perlu Validasi")
    ws5.append(
        [
            "Kode Pohon",
            "Nomor Pohon",
            "Nama Jalan",
            "Sisi Trotoar",
            "Nama Lokal",
            "Nama Ilmiah",
            "Skor AI (%)",
            "Status Validasi",
            "Konflik Identifikasi",
            "Konflik Metadata",
            "Alasan / Catatan Konflik",
        ]
    )
    for t in trees:
        needs_val = (
            t.status_validasi in ("Perlu validasi", "Tidak teridentifikasi", "Gagal diproses", "Perlu identifikasi ulang")
            or t.konflik_identifikasi
            or t.konflik_metadata
            or t.latitude is None
            or (t.skor_ai is not None and t.skor_ai < 60)
        )
        if not needs_val:
            continue
        reasons = []
        if t.konflik_identifikasi:
            reasons.append("Konflik Pl@ntNet vs Gemini")
        if t.konflik_metadata:
            reasons.append("Konflik metadata/koordinat")
        if t.latitude is None:
            reasons.append("Koordinat kosong")
        if t.catatan_konflik:
            reasons.append(t.catatan_konflik)
        ws5.append(
            [
                t.kode_pohon or "",
                t.nomor_pohon or "",
                t.nama_jalan or "",
                t.sisi_trotoar or "",
                t.nama_lokal or "",
                t.nama_ilmiah or "",
                round(t.skor_ai, 2) if t.skor_ai is not None else None,
                t.status_validasi or "",
                "Ya" if t.konflik_identifikasi else "Tidak",
                "Ya" if t.konflik_metadata else "Tidak",
                "; ".join(reasons),
            ]
        )
    _style_sheet(ws5)

    # =========================================================================
    # SHEET 6 — Dokumentasi Foto
    # =========================================================================
    ws6 = wb.create_sheet("Dokumentasi Foto")
    ws6.append(
        [
            "Nomor Pohon",
            "Kode Pohon",
            "Nama Jalan",
            "Sisi Trotoar",
            "Jenis Pohon",
            "Thumbnail Foto",
            "Nama File Asli",
            "Koordinat (Lat, Lon)",
        ]
    )
    for t in trees:
        t_photos = photos_by_tree.get(t.id, [])
        coord_str = f"{t.latitude:.6f}, {t.longitude:.6f}" if t.latitude is not None and t.longitude is not None else ""
        sp_str = t.nama_lokal or t.nama_ilmiah or "Belum teridentifikasi"
        if not t_photos:
            ws6.append([t.nomor_pohon, t.kode_pohon, t.nama_jalan, t.sisi_trotoar, sp_str, "(Tanpa foto)", "", coord_str])
            continue
        for p in t_photos:
            r = ws6.max_row + 1
            ws6.append(
                [
                    t.nomor_pohon or "",
                    t.kode_pohon or "",
                    t.nama_jalan or "",
                    t.sisi_trotoar or "",
                    sp_str,
                    "" if include_thumbnails else "(Thumbnail dinonaktifkan)",
                    p.file_name,
                    coord_str,
                ]
            )
            if include_thumbnails and p.thumbnail_path and Path(p.thumbnail_path).exists():
                try:
                    xl_img = XLImage(p.thumbnail_path)
                    xl_img.width = 90
                    xl_img.height = 90
                    ws6.add_image(xl_img, f"F{r}")
                    ws6.row_dimensions[r].height = 72
                except Exception:
                    ws6.cell(r, 6).value = "(Gagal muat thumbnail)"
    _style_sheet(ws6, col_widths={6: 18} if include_thumbnails else None)

    # =========================================================================
    # SHEET 7 — Urutan Pohon
    # =========================================================================
    ws7 = wb.create_sheet("Urutan Pohon")
    ws7.append(
        [
            "Urutan",
            "Nomor Pohon",
            "Kode Pohon",
            "Nama Jalan",
            "Segmen",
            "Sisi Trotoar",
            "Nama Lokal",
            "Nama Ilmiah",
            "Tanggal Survei",
            "Jam Survei",
            "Status Validasi",
        ]
    )
    for idx, t in enumerate(trees, start=1):
        ws7.append(
            [
                idx,
                t.nomor_pohon or "",
                t.kode_pohon or "",
                t.nama_jalan or "",
                t.segmen or "",
                t.sisi_trotoar or "",
                t.nama_lokal or "",
                t.nama_ilmiah or "",
                t.tanggal_survei or "",
                t.jam_survei or "",
                t.status_validasi or "",
            ]
        )
        ws7.cell(ws7.max_row, 8).font = ITALIC_FONT
    _style_sheet(ws7)

    # =========================================================================
    # SHEET 8 — Log Identifikasi & Validasi
    # =========================================================================
    ws8 = wb.create_sheet("Log Identifikasi")
    ws8.append(
        [
            "Kode Pohon",
            "ID Pohon",
            "Sumber / Provider",
            "Kandidat #1",
            "Skor #1 (%)",
            "Kandidat #2",
            "Skor #2 (%)",
            "Kandidat #3",
            "Skor #3 (%)",
            "Status API",
            "Riwayat Validasi Terakhir",
            "Waktu",
        ]
    )
    tree_map = {t.id: t for t in trees}
    tree_ids = list(tree_map.keys())
    if tree_ids:
        id_logs = (
            session.query(IdentificationResult)
            .filter(IdentificationResult.tree_id.in_(tree_ids))
            .order_by(IdentificationResult.created_at.desc())
            .all()
        )
        val_logs: Dict[str, str] = {}
        for vl in (
            session.query(ValidationHistory)
            .filter(ValidationHistory.tree_id.in_(tree_ids))
            .order_by(ValidationHistory.created_at.desc())
            .all()
        ):
            if vl.tree_id not in val_logs:
                val_logs[vl.tree_id] = f"{vl.action}: {vl.new_scientific or vl.new_local} ({vl.new_status})"

        for lg in id_logs:
            t = tree_map.get(lg.tree_id)
            ws8.append(
                [
                    t.kode_pohon if t else "",
                    lg.tree_id,
                    lg.provider,
                    lg.top1_scientific,
                    lg.top1_score,
                    lg.top2_scientific,
                    lg.top2_score,
                    lg.top3_scientific,
                    lg.top3_score,
                    lg.status,
                    val_logs.get(lg.tree_id, ""),
                    lg.created_at.strftime("%Y-%m-%d %H:%M:%S") if lg.created_at else "",
                ]
            )
    _style_sheet(ws8)

    wb.save(output_path)
    return output_path


def export_to_user_template(
    session: Session,
    project_id: int,
    template_path: Path,
    column_mapping: Dict[str, str],
    sheet_name: Optional[str] = None,
    start_row: int = 2,
    output_path: Optional[Path] = None,
) -> Path:
    """
    Isi template Excel formulir survei milik pengguna berdasarkan pemetaan kolom
    {huruf_kolom_atau_header: nama_field_tree}.
    """
    ensure_directories()
    wb = openpyxl.load_workbook(template_path)
    ws = wb[sheet_name] if sheet_name and sheet_name in wb.sheetnames else wb.active
    trees = _query_trees(session, project_id, exclude_mock=True)

    # Peta header baris (start_row - 1) -> nomor kolom
    header_row = max(1, start_row - 1)
    header_to_col: Dict[str, int] = {}
    for c in range(1, ws.max_column + 1):
        val = ws.cell(header_row, c).value
        if val is not None:
            header_to_col[str(val).strip()] = c

    for idx, t in enumerate(trees):
        r = start_row + idx
        for tmpl_col, field_name in column_mapping.items():
            if not field_name or field_name == "(Kosongkan)":
                continue
            col_idx = header_to_col.get(tmpl_col)
            if col_idx is None:
                continue
            val = getattr(t, field_name, "")
            ws.cell(r, col_idx).value = val

    if output_path is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = EXPORTS_DIR / f"Template_Terisi_{ts}.xlsx"
    wb.save(output_path)
    return Path(output_path)
