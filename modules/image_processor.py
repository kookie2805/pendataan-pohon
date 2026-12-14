"""Pengolahan gambar, thumbnail, pemindaian folder lokal masif (20.000+ foto), import ZIP & Excel/CSV."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, Generator, Iterable, List, Optional, Tuple

import imagehash
import pandas as pd
from PIL import Image, ImageOps
from sqlalchemy.orm import Session

from config.settings import (
    ORIGINAL_PHOTOS_DIR,
    SUPPORTED_IMAGE_EXTENSIONS,
    TEMP_DIR,
    THUMBNAILS_DIR,
    get_bool_setting,
    get_float_setting,
)
from database.models import Location, Photo, TreeIndividual
from modules.exif_reader import exif_to_json, extract_exif_metadata
from utils.helpers import (
    classify_subfolder_metadata,
    compute_sha256,
    get_logger,
    make_location_code,
    natural_sort_key,
)

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except Exception:
    pass

logger = get_logger("image_processor")


def is_supported_image(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in SUPPORTED_IMAGE_EXTENSIONS


def iter_local_images(root_folder: Path, recursive: bool = True) -> Generator[Path, None, None]:
    """Generator hemat RAM untuk memindai 20.000+ foto lokal tanpa memuat semuanya sekaligus."""
    root = Path(root_folder)
    if not root.exists():
        return
    if recursive:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames.sort(key=natural_sort_key)
            filenames.sort(key=natural_sort_key)
            for fname in filenames:
                p = Path(dirpath) / fname
                if p.suffix.lower() in SUPPORTED_IMAGE_EXTENSIONS:
                    yield p
    else:
        for p in sorted(root.iterdir(), key=lambda x: natural_sort_key(x.name)):
            if is_supported_image(p):
                yield p


def count_local_images(root_folder: Path, recursive: bool = True) -> Dict[str, int]:
    """Hitung jumlah foto dan ringkasan per subfolder secara cepat."""
    by_folder: Dict[str, int] = {}
    total = 0
    root = Path(root_folder)
    for p in iter_local_images(root, recursive=recursive):
        total += 1
        try:
            rel = str(p.parent.relative_to(root))
        except ValueError:
            rel = p.parent.name
        if rel == ".":
            rel = root.name
        by_folder[rel] = by_folder.get(rel, 0) + 1
    return {"total": total, "by_folder": by_folder}


def generate_thumbnail(
    image_path: Path, photo_id: str, max_size: Tuple[int, int] = (420, 420)
) -> Optional[str]:
    """Buat thumbnail ringan (tanpa mengubah foto asli)."""
    THUMBNAILS_DIR.mkdir(parents=True, exist_ok=True)
    thumb_path = THUMBNAILS_DIR / f"{photo_id}.jpg"
    if thumb_path.exists():
        return str(thumb_path)
    try:
        with Image.open(image_path) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            elif img.mode == "L":
                img = img.convert("RGB")
            img.thumbnail(max_size, Image.Resampling.LANCZOS)
            img.save(thumb_path, format="JPEG", quality=82, optimize=True)
        return str(thumb_path)
    except Exception as exc:
        logger.warning("Gagal membuat thumbnail %s: %s", image_path.name, exc)
        return None


def compute_phash(image_path: Path) -> str:
    """Hitung perceptual hash (pHash) untuk deteksi duplikasi visual."""
    try:
        with Image.open(image_path) as img:
            img = ImageOps.exif_transpose(img)
            return str(imagehash.phash(img))
    except Exception:
        return ""


def prepare_image_for_external_api(
    image_path: Path,
    max_dim: int = 1280,
    strip_exif: Optional[bool] = None,
    mask_watermark: Optional[bool] = None,
    watermark_bottom_ratio: Optional[float] = None,
) -> Path:
    """
    Buat salinan sementara teroptimasi sebelum dikirim ke API eksternal:
    - Tidak pernah mengubah file asli.
    - Menghapus metadata EXIF/GPS (privasi).
    - Opsional memotong/menutupi area watermark bawah.
    - Mengubah resolusi ke max_dim agar unggahan cepat & hemat bandwidth.
    """
    TEMP_DIR.mkdir(parents=True, exist_ok=True)
    if strip_exif is None:
        strip_exif = get_bool_setting("STRIP_EXIF_BEFORE_API", True)
    if mask_watermark is None:
        mask_watermark = get_bool_setting("MASK_WATERMARK_BEFORE_API", True)
    if watermark_bottom_ratio is None:
        watermark_bottom_ratio = get_float_setting("WATERMARK_BOTTOM_RATIO", 0.22)

    key = hashlib.md5(
        f"{image_path}|{max_dim}|{strip_exif}|{mask_watermark}|{watermark_bottom_ratio}".encode()
    ).hexdigest()
    out_path = TEMP_DIR / f"api_{key}.jpg"

    with Image.open(image_path) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode != "RGB":
            img = img.convert("RGB")

        w, h = img.size
        if mask_watermark and 0.05 <= watermark_bottom_ratio <= 0.40 and h > 300:
            crop_h = int(h * (1.0 - watermark_bottom_ratio))
            img = img.crop((0, 0, w, crop_h))

        img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        # Simpan tanpa EXIF bytes (strip_exif)
        img.save(out_path, format="JPEG", quality=88, optimize=True)

    return out_path


def crop_watermark_preview(image_path: Path, bottom_ratio: float = 0.28) -> Optional[Image.Image]:
    """Potong bagian bawah gambar (area watermark Timemark / GPS Map Camera) untuk preview zoom."""
    try:
        with Image.open(image_path) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode != "RGB":
                img = img.convert("RGB")
            w, h = img.size
            y0 = max(0, int(h * (1.0 - bottom_ratio)))
            return img.crop((0, y0, w, h)).copy()
    except Exception:
        return None


def _get_or_create_location(
    session: Session,
    project_id: int,
    nama_jalan: str,
    sisi_trotoar: str = "",
    segmen: str = "",
) -> Optional[Location]:
    if not nama_jalan:
        return None
    loc = (
        session.query(Location)
        .filter(
            Location.project_id == project_id,
            Location.nama_jalan == nama_jalan,
            Location.sisi_trotoar == (sisi_trotoar or ""),
            Location.segmen == (segmen or ""),
        )
        .first()
    )
    if loc is None:
        loc = Location(
            project_id=project_id,
            kota="Kota Semarang",
            nama_jalan=nama_jalan,
            kode_lokasi=make_location_code(nama_jalan),
            segmen=segmen or "",
            sisi_trotoar=sisi_trotoar or "",
        )
        session.add(loc)
        session.flush()
    return loc


def ingest_photo_file(
    session: Session,
    project_id: int,
    file_path: Path,
    storage_mode: str = "local_reference",
    root_folder: Optional[Path] = None,
    override_jalan: Optional[str] = None,
    override_sisi: Optional[str] = None,
    override_segmen: Optional[str] = None,
    create_tree_individual: bool = True,
    make_thumbnail: bool = True,
    compute_hashes: bool = True,
    skip_if_exists: bool = True,
) -> Tuple[Optional[Photo], bool]:
    """
    Daftarkan satu file foto ke database (referensi lokal tanpa menyalin file asli).
    Mengembalikan (Photo, is_new).
    """
    abs_path = str(Path(file_path).resolve())
    if skip_if_exists:
        existing = (
            session.query(Photo)
            .filter(Photo.project_id == project_id, Photo.original_path == abs_path)
            .first()
        )
        if existing is not None:
            return existing, False

    exif = extract_exif_metadata(Path(abs_path))
    file_size = Path(abs_path).stat().st_size if Path(abs_path).exists() else 0

    meta = (
        classify_subfolder_metadata(root_folder, Path(abs_path))
        if root_folder
        else {"nama_jalan": None, "sisi_trotoar": None, "segmen": None, "subfolder_rel": ""}
    )
    nama_jalan = override_jalan or meta.get("nama_jalan") or ""
    sisi_trotoar = override_sisi or meta.get("sisi_trotoar") or ""
    segmen = override_segmen or meta.get("segmen") or ""

    loc = _get_or_create_location(session, project_id, nama_jalan, sisi_trotoar, segmen)

    tree: Optional[TreeIndividual] = None
    if create_tree_individual:
        tree = TreeIndividual(
            project_id=project_id,
            location_id=loc.id if loc else None,
            nama_jalan=nama_jalan,
            sisi_trotoar=sisi_trotoar,
            segmen=segmen,
            latitude=exif.get("latitude"),
            longitude=exif.get("longitude"),
            sumber_koordinat="EXIF" if exif.get("latitude") is not None else "",
            tanggal_survei=exif.get("date", ""),
            jam_survei=exif.get("time", ""),
            sumber_waktu="EXIF" if exif.get("date") else "",
            status_validasi="Belum diproses",
        )
        session.add(tree)
        session.flush()

    sha256 = compute_sha256(Path(abs_path)) if compute_hashes else ""
    phash = compute_phash(Path(abs_path)) if compute_hashes else ""

    photo = Photo(
        project_id=project_id,
        tree_id=tree.id if tree else None,
        file_name=Path(abs_path).name,
        original_path=abs_path,
        storage_mode=storage_mode,
        relative_folder=meta.get("subfolder_rel", ""),
        file_size=file_size,
        width=exif.get("width"),
        height=exif.get("height"),
        mime_type=exif.get("mime_type", "image/jpeg"),
        sha256_hash=sha256,
        phash=phash,
        exif_json=exif_to_json(exif),
        exif_lat=exif.get("latitude"),
        exif_lon=exif.get("longitude"),
        exif_datetime=exif.get("datetime_raw", ""),
        is_primary=True,
        processing_status="Belum diproses",
    )
    session.add(photo)
    session.flush()

    if make_thumbnail:
        thumb = generate_thumbnail(Path(abs_path), photo.id)
        if thumb:
            photo.thumbnail_path = thumb

    return photo, True


def scan_and_register_local_folder(
    session: Session,
    project_id: int,
    root_folder: Path,
    recursive: bool = True,
    override_jalan: Optional[str] = None,
    override_sisi: Optional[str] = None,
    make_thumbnail: bool = True,
    compute_hashes: bool = True,
    commit_every: int = 50,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
) -> Dict[str, int]:
    """
    Pindai folder lokal secara rekursif dan daftarkan foto menggunakan referensi path lokal.
    Dirancang untuk 20.000+ foto dengan commit berkala dan pemakaian RAM minimal.
    """
    root = Path(root_folder)
    if not root.exists():
        raise FileNotFoundError(f"Folder tidak ditemukan: {root}")

    all_paths = list(iter_local_images(root, recursive=recursive))
    total = len(all_paths)
    added = 0
    skipped = 0
    errors = 0

    for idx, p in enumerate(all_paths, start=1):
        try:
            _, is_new = ingest_photo_file(
                session=session,
                project_id=project_id,
                file_path=p,
                storage_mode="local_reference",
                root_folder=root,
                override_jalan=override_jalan,
                override_sisi=override_sisi,
                make_thumbnail=make_thumbnail,
                compute_hashes=compute_hashes,
                skip_if_exists=True,
            )
            if is_new:
                added += 1
            else:
                skipped += 1
        except Exception as exc:
            errors += 1
            logger.error("Gagal memindai %s: %s", p, exc)

        if idx % commit_every == 0:
            session.commit()

        if progress_callback:
            progress_callback(idx, total, p.name)

    session.commit()
    return {"total_found": total, "added": added, "skipped_existing": skipped, "errors": errors}


def save_uploaded_files(
    session: Session,
    project_id: int,
    uploaded_files: Iterable,
    nama_jalan: str = "",
    sisi_trotoar: str = "",
) -> Dict[str, int]:
    """Simpan file yang diunggah lewat browser Streamlit ke data/original_photos lalu daftarkan."""
    batch_dir = ORIGINAL_PHOTOS_DIR / f"upload_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    batch_dir.mkdir(parents=True, exist_ok=True)
    added = 0
    skipped = 0
    errors = 0

    for uf in uploaded_files:
        try:
            ext = Path(uf.name).suffix.lower()
            if ext not in SUPPORTED_IMAGE_EXTENSIONS:
                skipped += 1
                continue
            target = batch_dir / Path(uf.name).name
            if target.exists():
                stem = target.stem
                target = batch_dir / f"{stem}_{added}{ext}"
            with open(target, "wb") as f:
                f.write(uf.getbuffer())
            _, is_new = ingest_photo_file(
                session=session,
                project_id=project_id,
                file_path=target,
                storage_mode="copied",
                override_jalan=nama_jalan or None,
                override_sisi=sisi_trotoar or None,
            )
            if is_new:
                added += 1
            else:
                skipped += 1
        except Exception as exc:
            errors += 1
            logger.error("Gagal upload %s: %s", getattr(uf, "name", "unknown"), exc)

    session.commit()
    return {"added": added, "skipped": skipped, "errors": errors}


def import_zip_archive(
    session: Session,
    project_id: int,
    zip_path_or_buffer,
    override_jalan: Optional[str] = None,
    override_sisi: Optional[str] = None,
) -> Dict[str, int]:
    """Ekstrak file ZIP dokumentasi survei dan daftarkan seluruh foto di dalamnya."""
    extract_dir = ORIGINAL_PHOTOS_DIR / f"zip_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    extract_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(zip_path_or_buffer, "r") as zf:
        for member in zf.infolist():
            if member.is_dir():
                continue
            # Proteksi zip-slip
            member_path = Path(member.filename)
            if member_path.is_absolute() or ".." in member_path.parts:
                continue
            if member_path.suffix.lower() not in SUPPORTED_IMAGE_EXTENSIONS:
                continue
            dest = extract_dir / member_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member) as src, open(dest, "wb") as dst:
                shutil.copyfileobj(src, dst)

    stats = scan_and_register_local_folder(
        session=session,
        project_id=project_id,
        root_folder=extract_dir,
        recursive=True,
        override_jalan=override_jalan,
        override_sisi=override_sisi,
    )
    # Tandai storage_mode = zip_extracted
    for ph in (
        session.query(Photo)
        .filter(Photo.project_id == project_id, Photo.original_path.like(f"{extract_dir}%"))
        .all()
    ):
        ph.storage_mode = "zip_extracted"
    session.commit()
    return stats


def import_timemark_tabular(
    session: Session,
    project_id: int,
    file_path_or_buffer,
    is_csv: bool = False,
) -> Dict[str, int]:
    """
    Import Excel Report Timemark atau CSV data survei sebelumnya.
    Mencocokkan berdasarkan nama file foto (prioritas 1 sumber data!).
    """
    df = pd.read_csv(file_path_or_buffer) if is_csv else pd.read_excel(file_path_or_buffer)
    cols_lower = {c.lower().strip(): c for c in df.columns}

    def _find_col(candidates: List[str]) -> Optional[str]:
        for cand in candidates:
            for cl, orig in cols_lower.items():
                if cand in cl:
                    return orig
        return None

    col_file = _find_col(["file", "foto", "photo", "image", "nama_file", "filename"])
    col_lat = _find_col(["lat", "lintang"])
    col_lon = _find_col(["lon", "lng", "bujur"])
    col_date = _find_col(["tanggal", "date"])
    col_time = _find_col(["jam", "waktu", "time"])
    col_addr = _find_col(["alamat", "address", "lokasi", "location"])
    col_jalan = _find_col(["jalan", "street", "ruas"])
    col_sisi = _find_col(["sisi", "trotoar", "side"])
    col_no = _find_col(["nomor", "no_pohon", "tree_no", "no."])
    col_surv = _find_col(["surveyor", "petugas", "observer"])
    col_local = _find_col(["nama_lokal", "jenis", "species_local"])
    col_sci = _find_col(["nama_ilmiah", "scientific"])
    col_note = _find_col(["catatan", "note", "keterangan"])

    matched = 0
    created_trees = 0

    for _, row in df.iterrows():
        fname = str(row[col_file]).strip() if col_file and pd.notna(row[col_file]) else ""
        lat = float(row[col_lat]) if col_lat and pd.notna(row[col_lat]) else None
        lon = float(row[col_lon]) if col_lon and pd.notna(row[col_lon]) else None
        dt_str = str(row[col_date]).strip() if col_date and pd.notna(row[col_date]) else ""
        tm_str = str(row[col_time]).strip() if col_time and pd.notna(row[col_time]) else ""
        addr = str(row[col_addr]).strip() if col_addr and pd.notna(row[col_addr]) else ""
        jalan = str(row[col_jalan]).strip() if col_jalan and pd.notna(row[col_jalan]) else ""
        sisi = str(row[col_sisi]).strip() if col_sisi and pd.notna(row[col_sisi]) else ""
        no_pohon = str(row[col_no]).strip() if col_no and pd.notna(row[col_no]) else ""
        surveyor = str(row[col_surv]).strip() if col_surv and pd.notna(row[col_surv]) else ""
        lokal = str(row[col_local]).strip() if col_local and pd.notna(row[col_local]) else ""
        ilmiah = str(row[col_sci]).strip() if col_sci and pd.notna(row[col_sci]) else ""
        note = str(row[col_note]).strip() if col_note and pd.notna(row[col_note]) else ""

        photo = None
        if fname:
            base = Path(fname).name
            photo = (
                session.query(Photo)
                .filter(Photo.project_id == project_id, Photo.file_name == base)
                .first()
            )

        if photo is not None:
            matched += 1
            photo.import_lat = lat
            photo.import_lon = lon
            photo.import_date = dt_str
            photo.import_time = tm_str
            photo.import_tree_number = no_pohon
            photo.import_surveyor = surveyor
            photo.import_address = addr
            photo.import_json = json.dumps(
                {k: (None if pd.isna(v) else str(v)) for k, v in row.items()},
                ensure_ascii=False,
            )
            if photo.tree:
                from modules.timemark_ocr import reconcile_tree_metadata

                if jalan:
                    photo.tree.nama_jalan = jalan
                if sisi:
                    photo.tree.sisi_trotoar = sisi
                if lokal and not photo.tree.nama_lokal:
                    photo.tree.nama_lokal = lokal
                if ilmiah and not photo.tree.nama_ilmiah:
                    photo.tree.nama_ilmiah = ilmiah
                if note and not photo.tree.catatan:
                    photo.tree.catatan = note
                reconcile_tree_metadata(photo.tree, photo)
        else:
            # Buat record individu pohon dari CSV/Excel survei sebelumnya
            tree = TreeIndividual(
                project_id=project_id,
                nomor_pohon=no_pohon,
                nama_jalan=jalan,
                sisi_trotoar=sisi,
                nama_lokal=lokal,
                nama_ilmiah=ilmiah,
                latitude=lat,
                longitude=lon,
                sumber_koordinat="Impor Excel/CSV" if lat is not None else "",
                tanggal_survei=dt_str,
                jam_survei=tm_str,
                sumber_waktu="Impor Excel/CSV" if dt_str else "",
                alamat_terdeteksi=addr,
                nama_surveyor=surveyor,
                catatan=note,
                status_validasi="Perlu validasi",
            )
            session.add(tree)
            created_trees += 1

    session.commit()
    return {"rows": len(df), "matched_photos": matched, "created_trees": created_trees}
