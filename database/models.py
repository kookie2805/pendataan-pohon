"""Model relasional SQLAlchemy untuk Semarang Tree Inventory."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class Project(Base):
    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(200), nullable=False, unique=True)
    city = Column(String(120), nullable=False, default="Kota Semarang")
    description = Column(Text, default="")
    survey_date = Column(String(50), default="")
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    locations = relationship("Location", back_populates="project", cascade="all, delete-orphan")
    trees = relationship("TreeIndividual", back_populates="project", cascade="all, delete-orphan")
    photos = relationship("Photo", back_populates="project", cascade="all, delete-orphan")


class Location(Base):
    __tablename__ = "locations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    kota = Column(String(120), default="Kota Semarang")
    kecamatan = Column(String(120), default="")
    kelurahan = Column(String(120), default="")
    nama_jalan = Column(String(200), nullable=False, index=True)
    kode_lokasi = Column(String(30), default="")
    segmen = Column(String(120), default="")
    sisi_trotoar = Column(String(80), default="")
    arah_awal = Column(String(200), default="")
    arah_akhir = Column(String(200), default="")
    catatan = Column(Text, default="")
    created_at = Column(DateTime, default=utcnow)

    project = relationship("Project", back_populates="locations")
    trees = relationship("TreeIndividual", back_populates="location")


class TreeIndividual(Base):
    __tablename__ = "tree_individuals"

    id = Column(String(36), primary_key=True, default=new_uuid)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    location_id = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True, index=True)

    # Penomoran survei
    nomor_pohon = Column(String(50), default="", index=True)
    nomor_urut = Column(Integer, nullable=True, index=True)
    kode_pohon = Column(String(100), default="", index=True)
    manual_order = Column(Integer, nullable=True)

    # Lokasi administratif & ruas
    kecamatan = Column(String(120), default="")
    kelurahan = Column(String(120), default="")
    nama_jalan = Column(String(200), default="", index=True)
    segmen = Column(String(120), default="")
    sisi_trotoar = Column(String(80), default="", index=True)

    # Taksonomi
    nama_lokal = Column(String(200), default="", index=True)
    nama_ilmiah = Column(String(200), default="", index=True)
    genus = Column(String(120), default="")
    famili = Column(String(120), default="", index=True)
    tingkat_takson = Column(String(50), default="Belum teridentifikasi")

    # Koordinat & waktu
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    sumber_koordinat = Column(String(60), default="")
    tanggal_survei = Column(String(40), default="")
    jam_survei = Column(String(40), default="")
    sumber_waktu = Column(String(60), default="")
    alamat_terdeteksi = Column(Text, default="")
    nama_lokasi_terdeteksi = Column(String(255), default="")
    nama_kegiatan = Column(String(255), default="")

    # Hasil AI & konflik
    skor_ai = Column(Float, nullable=True)  # Skor asli API 0-100; NULL jika tidak tersedia
    tingkat_keyakinan = Column(String(60), default="Belum dapat dinilai")
    sumber_identifikasi = Column(String(80), default="")
    kandidat_alternatif_json = Column(Text, default="[]")
    karakteristik_visual = Column(Text, default="")
    konflik_identifikasi = Column(Boolean, default=False)
    konflik_metadata = Column(Boolean, default=False)
    catatan_konflik = Column(Text, default="")

    # Pengukuran lapangan (hanya input manual / impor survei, tidak boleh ditebak AI)
    kondisi_pohon = Column(String(80), default="")
    diameter_batang = Column(Float, nullable=True)
    tinggi_pohon = Column(Float, nullable=True)
    lebar_tajuk = Column(Float, nullable=True)

    # Petugas & validasi
    nama_surveyor = Column(String(150), default="")
    status_validasi = Column(String(60), default="Belum diproses", index=True)
    is_mock_test = Column(Boolean, default=False)
    catatan = Column(Text, default="")

    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    project = relationship("Project", back_populates="trees")
    location = relationship("Location", back_populates="trees")
    photos = relationship("Photo", back_populates="tree")
    identifications = relationship("IdentificationResult", back_populates="tree", cascade="all, delete-orphan")
    validation_logs = relationship("ValidationHistory", back_populates="tree", cascade="all, delete-orphan")


class Photo(Base):
    __tablename__ = "photos"

    id = Column(String(36), primary_key=True, default=new_uuid)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    tree_id = Column(String(36), ForeignKey("tree_individuals.id", ondelete="SET NULL"), nullable=True, index=True)

    file_name = Column(String(300), nullable=False)
    original_path = Column(Text, nullable=False)
    storage_mode = Column(String(40), default="local_reference")  # local_reference | copied | zip_extracted
    relative_folder = Column(String(400), default="")
    file_size = Column(Integer, default=0)
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    mime_type = Column(String(60), default="image/jpeg")
    thumbnail_path = Column(Text, default="")

    sha256_hash = Column(String(64), default="", index=True)
    phash = Column(String(32), default="", index=True)
    organ_hint = Column(String(30), default="auto")

    # EXIF metadata
    exif_json = Column(Text, default="{}")
    exif_lat = Column(Float, nullable=True)
    exif_lon = Column(Float, nullable=True)
    exif_datetime = Column(String(50), default="")

    # OCR Timemark / GPS Map Camera
    ocr_raw_text = Column(Text, default="")
    ocr_json = Column(Text, default="{}")
    ocr_lat = Column(Float, nullable=True)
    ocr_lon = Column(Float, nullable=True)
    ocr_date = Column(String(40), default="")
    ocr_time = Column(String(40), default="")
    ocr_address = Column(Text, default="")
    ocr_surveyor = Column(String(150), default="")
    ocr_tree_number = Column(String(60), default="")
    ocr_notes = Column(Text, default="")
    ocr_processed = Column(Boolean, default=False, index=True)

    # Data Impor Excel Timemark / CSV
    import_json = Column(Text, default="{}")
    import_lat = Column(Float, nullable=True)
    import_lon = Column(Float, nullable=True)
    import_date = Column(String(40), default="")
    import_time = Column(String(40), default="")
    import_tree_number = Column(String(60), default="")
    import_surveyor = Column(String(150), default="")
    import_address = Column(Text, default="")

    is_primary = Column(Boolean, default=True)
    processing_status = Column(String(50), default="Belum diproses", index=True)
    error_message = Column(Text, default="")
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    project = relationship("Project", back_populates="photos")
    tree = relationship("TreeIndividual", back_populates="photos")

    __table_args__ = (
        Index("idx_photos_project_path", "project_id", "original_path"),
    )


class IdentificationResult(Base):
    __tablename__ = "identification_results"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tree_id = Column(String(36), ForeignKey("tree_individuals.id", ondelete="CASCADE"), nullable=False, index=True)
    photo_hash_key = Column(String(128), default="", index=True)
    provider = Column(String(40), nullable=False)  # plantnet | gemini | mock_test

    top1_scientific = Column(String(200), default="")
    top1_local = Column(String(200), default="")
    top1_genus = Column(String(120), default="")
    top1_family = Column(String(120), default="")
    top1_score = Column(Float, nullable=True)

    top2_scientific = Column(String(200), default="")
    top2_score = Column(Float, nullable=True)
    top3_scientific = Column(String(200), default="")
    top3_score = Column(Float, nullable=True)

    candidates_json = Column(Text, default="[]")
    morphological_notes = Column(Text, default="")
    raw_response_json = Column(Text, default="{}")
    is_mock_test = Column(Boolean, default=False)
    status = Column(String(40), default="success")
    error_message = Column(Text, default="")
    api_calls_used = Column(Integer, default=1)
    created_at = Column(DateTime, default=utcnow)

    tree = relationship("TreeIndividual", back_populates="identifications")


class ValidationHistory(Base):
    __tablename__ = "validation_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tree_id = Column(String(36), ForeignKey("tree_individuals.id", ondelete="CASCADE"), nullable=False, index=True)
    action = Column(String(80), nullable=False)
    old_scientific = Column(String(200), default="")
    new_scientific = Column(String(200), default="")
    old_local = Column(String(200), default="")
    new_local = Column(String(200), default="")
    old_status = Column(String(60), default="")
    new_status = Column(String(60), default="")
    validator_name = Column(String(120), default="Pengguna")
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=utcnow)

    tree = relationship("TreeIndividual", back_populates="validation_logs")


class NumberingHistory(Base):
    __tablename__ = "numbering_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    batch_uid = Column(String(36), nullable=False, index=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    tree_id = Column(String(36), ForeignKey("tree_individuals.id", ondelete="CASCADE"), nullable=False, index=True)
    old_nomor_pohon = Column(String(50), default="")
    new_nomor_pohon = Column(String(50), default="")
    old_nomor_urut = Column(Integer, nullable=True)
    new_nomor_urut = Column(Integer, nullable=True)
    old_kode_pohon = Column(String(100), default="")
    new_kode_pohon = Column(String(100), default="")
    reason = Column(String(200), default="")
    created_at = Column(DateTime, default=utcnow)


class DuplicateCandidate(Base):
    __tablename__ = "duplicate_candidates"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    photo_id_a = Column(String(36), ForeignKey("photos.id", ondelete="CASCADE"), nullable=False)
    photo_id_b = Column(String(36), ForeignKey("photos.id", ondelete="CASCADE"), nullable=False)
    category = Column(String(60), default="kandidat_duplikat")
    phash_distance = Column(Integer, nullable=True)
    coord_distance_m = Column(Float, nullable=True)
    time_diff_sec = Column(Float, nullable=True)
    same_sha256 = Column(Boolean, default=False)
    same_watermark_no = Column(Boolean, default=False)
    status = Column(String(60), default="Belum diperiksa", index=True)
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=utcnow)


class SpeciesReference(Base):
    __tablename__ = "species_references"

    id = Column(Integer, primary_key=True, autoincrement=True)
    nama_lokal = Column(String(150), nullable=False, index=True)
    nama_ilmiah = Column(String(200), nullable=False, index=True)
    sinonim = Column(Text, default="")
    genus = Column(String(120), default="")
    famili = Column(String(120), default="")
    karakteristik = Column(Text, default="")
    umum_di_semarang = Column(Boolean, default=True)
    sumber_taksonomi = Column(String(120), default="POWO / GBIF / Catalogue of Life")
    created_at = Column(DateTime, default=utcnow)


class BatchJob(Base):
    __tablename__ = "batch_jobs"

    id = Column(String(36), primary_key=True, default=new_uuid)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    job_type = Column(String(50), nullable=False)
    status = Column(String(40), default="queued", index=True)
    total_items = Column(Integer, default=0)
    processed_items = Column(Integer, default=0)
    success_items = Column(Integer, default=0)
    failed_items = Column(Integer, default=0)
    skipped_cached_items = Column(Integer, default=0)
    api_requests_used = Column(Integer, default=0)
    config_json = Column(Text, default="{}")
    started_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)
    finished_at = Column(DateTime, nullable=True)
    last_error = Column(Text, default="")
