"""Pengujian otomatis menyeluruh untuk Semarang Tree Inventory – AI Tree Identification System."""
from __future__ import annotations

import io
import shutil
import threading
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import geopandas as gpd
import openpyxl
import pytest
from PIL import Image

from database.db import backup_database, get_session, init_db, restore_database
from database.models import (
    BatchJob,
    DuplicateCandidate,
    Photo,
    Project,
    SpeciesReference,
    TreeIndividual,
    ValidationHistory,
)
from modules.batch_processor import estimate_batch_cost, run_batch_identification
from modules.duplicate_detector import (
    merge_photos_to_tree,
    scan_duplicate_candidates,
    split_photo_to_new_tree,
)
from modules.excel_export import export_inventory_excel, export_to_user_template
from modules.exif_reader import extract_exif_metadata
from modules.gis_export import export_spatial_data
from modules.image_processor import (
    import_timemark_tabular,
    import_zip_archive,
    prepare_image_for_external_api,
    scan_and_register_local_folder,
)
from modules.numbering import (
    apply_numbering_plan,
    preview_auto_numbering,
    preview_fix_double_numbers,
    undo_last_numbering,
)
from modules.plantnet_api import PlantNetError, identify_with_plantnet, parse_plantnet_response
from modules.timemark_ocr import (
    extract_and_save_timemark,
    parse_watermark_text,
    reconcile_tree_metadata,
)
from modules.validation import apply_bulk_validation, preview_bulk_validation, validate_tree

SAMPLE_PHOTO_DIR = Path(r"D:\pendataan-pohon\foto_pohon\jl-durian-banyumanik")


@pytest.fixture()
def temp_db(tmp_path: Path) -> Path:
    db_file = tmp_path / "test_inventory.db"
    init_db(db_file)
    return db_file


def _make_dummy_jpg(path: Path, color=(34, 139, 34), size=(400, 500)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", size, color=color)
    img.save(path, format="JPEG", quality=90)
    return path


def test_01_database_and_taxonomy_seed(temp_db: Path):
    with get_session(temp_db) as s:
        assert s.query(Project).count() >= 1
        assert s.query(SpeciesReference).count() >= 30


def test_02_real_photo_exif_ocr_and_privacy_sanitization(tmp_path: Path):
    real_photos = sorted(SAMPLE_PHOTO_DIR.glob("*.jpg"))
    if not real_photos:
        pytest.skip("Sample photo directory not present")
    sample = real_photos[0]
    orig_size = sample.stat().st_size

    # 1. EXIF & GPS extraction
    exif = extract_exif_metadata(sample)
    assert exif["latitude"] is not None and exif["longitude"] is not None
    assert -8.0 < exif["latitude"] < -6.0
    assert 109.0 < exif["longitude"] < 112.0
    assert exif["date"] != ""

    # 2. Privacy sanitization (EXIF stripped + watermark cropped, original untouched)
    sanitized = prepare_image_for_external_api(sample, max_dim=1024, strip_exif=True, mask_watermark=True)
    assert sanitized.exists()
    san_exif = extract_exif_metadata(sanitized)
    assert san_exif["latitude"] is None  # GPS stripped!
    assert sample.stat().st_size == orig_size  # Original untouched!

    # 3. OCR watermark extraction on real GPS Map Camera photo
    from modules.timemark_ocr import get_ocr_engine_status, run_ocr_on_image

    if get_ocr_engine_status()["available"]:
        raw_text, engine = run_ocr_on_image(sample)
        assert engine != "none"
        parsed = parse_watermark_text(raw_text)
        assert parsed["latitude"] is not None or parsed["alamat"] != ""


def test_03_watermark_parser_and_priority_reconciliation(temp_db: Path, tmp_path: Path):
    raw = (
        "Kecamatan Banyumanik, Jawa Tengah, Indonesia\n"
        "Jl. Durian Raya No.1c, Srondol Wetan, Kec. Banyumanik, Kota Semarang\n"
        "Lat -7.060877° Long 110.414775°\n"
        "Sabtu, 12/12/2026 02:29 PM GMT +07:00\n"
        "Surveyor: Budi Santoso\n"
        "No. Pohon: 15\n"
    )
    parsed = parse_watermark_text(raw)
    assert parsed["latitude"] == pytest.approx(-7.060877, abs=1e-4)
    assert parsed["longitude"] == pytest.approx(110.414775, abs=1e-4)
    assert parsed["tanggal"] == "2026-12-12"
    assert parsed["jam"] == "14:29:00"
    assert parsed["nama_surveyor"] == "Budi Santoso"
    assert parsed["nomor_pohon"] == "15"

    # Uji konflik koordinat (> 30m antara EXIF dan OCR) & prioritas Excel > EXIF > OCR
    with get_session(temp_db) as s:
        proj = s.query(Project).first()
        t = TreeIndividual(project_id=proj.id)
        s.add(t)
        s.flush()
        p = Photo(
            project_id=proj.id,
            tree_id=t.id,
            file_name="test.jpg",
            original_path=str(tmp_path / "test.jpg"),
            exif_lat=-7.06085,
            exif_lon=110.41478,
            ocr_lat=-7.06250,  # ~180m berbeda!
            ocr_lon=110.41478,
        )
        s.add(p)
        reconcile_tree_metadata(t, p, parsed_ocr=parsed)
        assert t.sumber_koordinat == "EXIF"
        assert t.konflik_metadata is True
        assert "Selisih koordinat" in t.catatan_konflik


def test_04_folder_scan_zip_import_and_tabular_import(temp_db: Path, tmp_path: Path):
    # Buat struktur folder survei
    survey_root = tmp_path / "survei"
    _make_dummy_jpg(survey_root / "jl-pandanaran" / "trotoar-kanan" / "pohon_1.jpg", color=(20, 120, 40))
    _make_dummy_jpg(survey_root / "jl-pandanaran" / "trotoar-kanan" / "pohon_2.jpg", color=(50, 140, 60))
    _make_dummy_jpg(survey_root / "jl-pandanaran" / "trotoar-kiri" / "pohon_3.jpg", color=(80, 100, 30))

    with get_session(temp_db) as s:
        proj = s.query(Project).first()
        res = scan_and_register_local_folder(s, proj.id, survey_root, recursive=True)
        assert res["total_found"] == 3
        assert res["added"] == 3

        # Re-scan tidak menduplikasi foto yang sudah ada
        res2 = scan_and_register_local_folder(s, proj.id, survey_root, recursive=True)
        assert res2["added"] == 0
        assert res2["skipped_existing"] == 3

        trees = s.query(TreeIndividual).filter(TreeIndividual.project_id == proj.id).all()
        assert any(t.sisi_trotoar == "Trotoar kanan" for t in trees)
        assert any(t.sisi_trotoar == "Trotoar kiri" for t in trees)

    # Uji ZIP import
    zip_buf = io.BytesIO()
    z_img = _make_dummy_jpg(tmp_path / "zip_src.jpg", color=(100, 120, 20))
    with zipfile.ZipFile(zip_buf, "w") as zf:
        zf.write(z_img, arcname="jl-pemuda/zip_tree_1.jpg")
    zip_buf.seek(0)

    with get_session(temp_db) as s:
        proj = s.query(Project).first()
        z_res = import_zip_archive(s, proj.id, zip_buf)
        assert z_res["added"] == 1

    # Uji CSV import (prioritas 1)
    csv_buf = io.StringIO("file_name,latitude,longitude,nomor_pohon,surveyor\npohon_1.jpg,-6.9851,110.4152,101,Andi\n")
    with get_session(temp_db) as s:
        proj = s.query(Project).first()
        t_res = import_timemark_tabular(s, proj.id, csv_buf, is_csv=True)
        assert t_res["matched_photos"] == 1
        ph = s.query(Photo).filter(Photo.file_name == "pohon_1.jpg").first()
        assert ph.tree.sumber_koordinat == "Excel Timemark"
        assert ph.tree.latitude == pytest.approx(-6.9851, abs=1e-4)
        assert ph.tree.nama_surveyor == "Andi"


def test_05_plantnet_error_handling_and_mock_batch_resume(temp_db: Path, tmp_path: Path):
    img_a = _make_dummy_jpg(tmp_path / "b1.jpg", color=(10, 90, 20))
    img_b = _make_dummy_jpg(tmp_path / "b2.jpg", color=(30, 110, 40))

    # 1. Uji penanganan API key tidak valid (401)
    mock_401 = MagicMock(status_code=401, text="Unauthorized")
    with patch("modules.plantnet_api.requests.post", return_value=mock_401):
        with pytest.raises(PlantNetError) as ei:
            identify_with_plantnet([img_a], api_key="invalid_key")
        assert ei.value.status_code == 401

    # 2. Uji penanganan batas API (429)
    mock_429 = MagicMock(status_code=429, text="Too Many Requests")
    with patch("modules.plantnet_api.requests.post", return_value=mock_429), patch("modules.plantnet_api.time.sleep"):
        with pytest.raises(PlantNetError) as ei2:
            identify_with_plantnet([img_a], api_key="valid_key", max_retries=2)
        assert ei2.value.status_code == 429

    # 3. Uji Batch Processing + Mock Test Tagging + Stop & Resume
    with get_session(temp_db) as s:
        proj = s.query(Project).first()
        scan_and_register_local_folder(s, proj.id, tmp_path, recursive=False)
        tids = [t.id for t in s.query(TreeIndividual).filter(TreeIndividual.project_id == proj.id).all()]
        est = estimate_batch_cost(s, tids)
        assert est["total_trees"] == 2

    # Jalankan batch dengan stop_event langsung aktif setelah 1 item (simulasi resume)
    stop_ev = threading.Event()
    def _stop_after_one(st_dict):
        if st_dict["processed"] >= 1:
            stop_ev.set()

    res1 = run_batch_identification(
        project_id=1,
        tree_ids=tids,
        concurrency=1,
        use_mock_test=True,
        stop_event=stop_ev,
        progress_callback=_stop_after_one,
        db_path=temp_db,
    )
    assert res1["processed"] >= 1

    # Lanjutkan sisa batch
    res2 = run_batch_identification(
        project_id=1,
        tree_ids=tids,
        concurrency=2,
        use_mock_test=True,
        resume_job_id=res1["job_id"],
        db_path=temp_db,
    )
    assert res2["status"] == "completed"

    with get_session(temp_db) as s:
        trees = s.query(TreeIndividual).all()
        assert all(t.is_mock_test is True for t in trees)
        assert all(t.nama_ilmiah == "Pterocarpus indicus" for t in trees)
        assert all(t.nama_lokal == "Angsana" for t in trees)


def test_06_numbering_double_fix_undo_merge_duplicates_validation(temp_db: Path, tmp_path: Path):
    # Buat 3 foto (2 identik untuk uji duplikasi)
    p1 = _make_dummy_jpg(tmp_path / "f1.jpg", color=(40, 100, 40))
    p2 = tmp_path / "f1_copy.jpg"
    shutil.copy2(p1, p2)
    p3 = _make_dummy_jpg(tmp_path / "f3.jpg", color=(120, 80, 20))

    with get_session(temp_db) as s:
        proj = s.query(Project).first()
        scan_and_register_local_folder(
            s, proj.id, tmp_path, recursive=False, override_jalan="Jl. Pandanaran", override_sisi="Trotoar kanan"
        )

        # Deteksi duplikasi (harus temukan p1 & p2 identik)
        dup_res = scan_duplicate_candidates(s, proj.id)
        assert dup_res["identik"] >= 1

        # Gabungkan p1 & p2 ke 1 individu pohon -> dari 3 pohon jadi 2 pohon unik
        photos = s.query(Photo).order_by(Photo.file_name.asc()).all()
        ph1, ph2 = photos[0], photos[1]
        m_res = merge_photos_to_tree(s, ph1.tree_id, [ph2.id])
        assert m_res["ok"] is True
        assert s.query(TreeIndividual).count() == 2

        # Pisahkan kembali -> jadi 3 individu pohon
        sp_res = split_photo_to_new_tree(s, ph2.id)
        assert sp_res["ok"] is True
        assert s.query(TreeIndividual).count() == 3

        # Penomoran otomatis + Undo
        plan = preview_auto_numbering(s, proj.id, mode="per_side", city_prefix="SMG")
        assert len(plan) == 3
        assert plan[0]["new_kode_pohon"].startswith("SMG-PND-KN-")
        apply_numbering_plan(s, proj.id, plan)

        undo_res = undo_last_numbering(s, proj.id)
        assert undo_res["ok"] is True

        # Koreksi nomor ganda: 78a, 78b, 79 -> 78, 79, 80
        trees = s.query(TreeIndividual).all()
        trees[0].nomor_pohon = "78a"
        trees[1].nomor_pohon = "78b"
        trees[2].nomor_pohon = "79"
        s.commit()

        fix_plan = preview_fix_double_numbers(s, proj.id)
        assert [x["new_nomor_pohon"] for x in fix_plan] == ["78", "79", "80"]
        apply_numbering_plan(s, proj.id, fix_plan, reason="Fix double")

        # Validasi & Bulk Validation
        trees = s.query(TreeIndividual).all()
        trees[0].nama_ilmiah = "Samanea saman"
        trees[0].skor_ai = 92.0
        trees[0].status_validasi = "Identifikasi AI selesai"
        s.commit()

        cands = preview_bulk_validation(s, proj.id, min_score=85.0)
        assert len(cands) == 1
        assert apply_bulk_validation(s, [cands[0].id]) == 1
        assert s.query(ValidationHistory).count() >= 1


def test_07_excel_8_sheets_template_gis_and_backup_restore(temp_db: Path, tmp_path: Path):
    with get_session(temp_db) as s:
        proj = s.query(Project).first()
        # 2 pohon berkoordinat + 1 pohon tanpa koordinat
        s.add_all(
            [
                TreeIndividual(
                    project_id=proj.id,
                    nomor_pohon="1",
                    nomor_urut=1,
                    kode_pohon="SMG-PND-KN-001",
                    nama_jalan="Jl. Pandanaran",
                    sisi_trotoar="Trotoar kanan",
                    nama_lokal="Angsana",
                    nama_ilmiah="Pterocarpus indicus",
                    genus="Pterocarpus",
                    famili="Fabaceae",
                    latitude=-6.9862,
                    longitude=110.4150,
                    sumber_koordinat="EXIF",
                    skor_ai=91.5,
                    tingkat_keyakinan="Keyakinan tinggi",
                    status_validasi="Tervalidasi",
                    is_mock_test=False,
                ),
                TreeIndividual(
                    project_id=proj.id,
                    nomor_pohon="2",
                    nomor_urut=2,
                    kode_pohon="SMG-PND-KR-001",
                    nama_jalan="Jl. Pandanaran",
                    sisi_trotoar="Trotoar kiri",
                    nama_lokal="Trembesi",
                    nama_ilmiah="Samanea saman",
                    genus="Samanea",
                    famili="Fabaceae",
                    latitude=-6.9865,
                    longitude=110.4155,
                    sumber_koordinat="EXIF",
                    skor_ai=55.0,
                    tingkat_keyakinan="Keyakinan rendah",
                    status_validasi="Perlu validasi",
                    is_mock_test=False,
                ),
                TreeIndividual(
                    project_id=proj.id,
                    nomor_pohon="3",
                    nomor_urut=3,
                    kode_pohon="SMG-PND-KN-002",
                    nama_jalan="Jl. Pandanaran",
                    sisi_trotoar="Trotoar kanan",
                    nama_lokal="Mahoni",
                    nama_ilmiah="Swietenia macrophylla",
                    genus="Swietenia",
                    famili="Meliaceae",
                    latitude=None,  # Tanpa koordinat!
                    longitude=None,
                    status_validasi="Tervalidasi",
                    is_mock_test=False,
                ),
            ]
        )
        s.commit()

        # 1. Ekspor Excel 8 Sheet
        xl_path = export_inventory_excel(
            s, proj.id, output_path=tmp_path / "out.xlsx", include_thumbnails=False
        )
        wb = openpyxl.load_workbook(xl_path)
        assert len(wb.sheetnames) == 8
        assert wb.sheetnames[0] == "Inventarisasi Pohon"
        assert wb["Inventarisasi Pohon"].max_row == 4  # 1 header + 3 individu pohon unik

        # 2. Ekspor ke template Excel pengguna
        tmpl_wb = openpyxl.Workbook()
        tmpl_ws = tmpl_wb.active
        tmpl_ws.append(["Kode", "Jenis", "Jalan"])
        tmpl_path = tmp_path / "user_template.xlsx"
        tmpl_wb.save(tmpl_path)

        filled = export_to_user_template(
            s,
            proj.id,
            tmpl_path,
            {"Kode": "kode_pohon", "Jenis": "nama_lokal", "Jalan": "nama_jalan"},
            output_path=tmp_path / "filled.xlsx",
        )
        wb_f = openpyxl.load_workbook(filled)
        assert wb_f.active.max_row == 4

        # 3. Ekspor GIS (CSV, GeoJSON, KML, KMZ, GeoPackage) — hanya 2 pohon berkoordinat!
        for fmt in ("csv", "geojson", "kml", "kmz", "gpkg"):
            out_g = export_spatial_data(s, proj.id, fmt=fmt, output_path=tmp_path / f"out.{fmt}")
            assert out_g.exists() and out_g.stat().st_size > 0

        gdf = gpd.read_file(tmp_path / "out.geojson")
        assert len(gdf) == 2
        assert str(gdf.crs) == "EPSG:4326"

    # 4. Backup & Restore database
    bk = backup_database(label="test", db_path=temp_db)
    assert bk.exists()
    with get_session(temp_db) as s:
        s.query(TreeIndividual).delete()
        s.commit()
        assert s.query(TreeIndividual).count() == 0

    restore_database(bk, db_path=temp_db)
    with get_session(temp_db) as s:
        assert s.query(TreeIndividual).count() == 3


def test_08_gemini_only_mode(temp_db: Path, tmp_path: Path):
    _make_dummy_jpg(tmp_path / "gem1.jpg", color=(25, 115, 35))
    with get_session(temp_db) as s:
        proj = s.query(Project).first()
        scan_and_register_local_folder(s, proj.id, tmp_path, recursive=False)
        tids = [t.id for t in s.query(TreeIndividual).filter(TreeIndividual.project_id == proj.id).all()]
        est = estimate_batch_cost(s, tids, ai_mode="gemini_only")
        assert est["plantnet_requests"] == 0
        assert est["gemini_requests"] == 1

    mock_gem = {
        "status": "success",
        "nama_lokal": "Trembesi",
        "nama_ilmiah": "Samanea saman",
        "genus": "Samanea",
        "famili": "Fabaceae",
        "tingkat_takson": "Spesies",
        "penilaian_kualitatif": "Tinggi",
        "karakteristik_visual": "Tajuk lebar memayung, daun majemuk menyirip ganda dua.",
        "kandidat_alternatif": ["Pterocarpus indicus"],
    }
    with patch("modules.batch_processor.identify_with_gemini", return_value=mock_gem):
        res = run_batch_identification(
            project_id=1,
            tree_ids=tids,
            concurrency=1,
            ai_mode="gemini_only",
            db_path=temp_db,
        )
    assert res["status"] == "completed"
    assert res["success"] == 1

    with get_session(temp_db) as s:
        t = s.query(TreeIndividual).first()
        assert t.nama_ilmiah == "Samanea saman"
        assert t.nama_lokal == "Trembesi"
        assert t.skor_ai is None  # Tidak mengarang skor numerik!
        assert t.sumber_identifikasi == "Gemini Vision"
        assert t.status_validasi == "Perlu validasi"

