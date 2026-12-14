"""Koneksi SQLite/SQLAlchemy, migrasi skema aman, backup & restore database."""
from __future__ import annotations

import shutil
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Generator, Optional

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from config.settings import BACKUPS_DIR, DB_PATH, ensure_directories
from database.models import Base, Project
from utils.helpers import get_logger

logger = get_logger("database")

_engine = None
_SessionLocal = None


def get_engine(db_path: Optional[Path] = None):
    global _engine, _SessionLocal
    target = Path(db_path) if db_path else DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)

    if _engine is None or (db_path is not None and str(_engine.url) != f"sqlite:///{target}"):
        engine = create_engine(
            f"sqlite:///{target}",
            connect_args={"check_same_thread": False, "timeout": 30},
            future=True,
        )

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.close()

        if db_path is None:
            _engine = engine
            _SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
        else:
            return engine
    return _engine


def get_session_factory(db_path: Optional[Path] = None):
    if db_path is not None:
        eng = get_engine(db_path)
        return sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    get_engine()
    return _SessionLocal


@contextmanager
def get_session(db_path: Optional[Path] = None) -> Generator[Session, None, None]:
    factory = get_session_factory(db_path)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def run_safe_migrations(engine) -> None:
    """Tambahkan kolom baru secara aman tanpa menghapus data lama."""
    insp = inspect(engine)
    existing_tables = set(insp.get_table_names())
    for table_name, table in Base.metadata.tables.items():
        if table_name not in existing_tables:
            continue
        existing_cols = {c["name"] for c in insp.get_columns(table_name)}
        for col in table.columns:
            if col.name not in existing_cols:
                col_type = col.type.compile(engine.dialect)
                with engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col.name} {col_type}"))
                logger.info("Migrasi skema: menambah kolom %s.%s (%s)", table_name, col.name, col_type)


def init_db(db_path: Optional[Path] = None) -> None:
    """Inisialisasi tabel database, migrasi aman, dan proyek default."""
    ensure_directories()
    engine = get_engine(db_path)
    Base.metadata.create_all(bind=engine)
    run_safe_migrations(engine)

    # Seed proyek default & referensi pohon jika belum ada
    from modules.taxonomy import seed_default_species

    with get_session(db_path) as session:
        if session.query(Project).count() == 0:
            default_proj = Project(
                name="Inventarisasi Pohon Kota Semarang 2026",
                city="Kota Semarang",
                description="Proyek awal inventarisasi pohon perkotaan Kota Semarang.",
            )
            session.add(default_proj)
            session.flush()
        seed_default_species(session)


def backup_database(label: str = "manual", db_path: Optional[Path] = None) -> Path:
    """Buat backup konsisten menggunakan SQLite online backup API."""
    ensure_directories()
    src = Path(db_path) if db_path else DB_PATH
    if not src.exists():
        raise FileNotFoundError(f"Database tidak ditemukan: {src}")

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_label = "".join(ch for ch in label if ch.isalnum() or ch in ("-", "_")) or "backup"
    dst = BACKUPS_DIR / f"tree_inventory_{safe_label}_{ts}.db"

    src_conn = sqlite3.connect(str(src))
    dst_conn = sqlite3.connect(str(dst))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    logger.info("Backup database berhasil: %s", dst)
    return dst


def restore_database(backup_file: Path, db_path: Optional[Path] = None) -> Path:
    """Pulihkan database dari file backup setelah membuat backup pengaman otomatis."""
    global _engine, _SessionLocal
    src_backup = Path(backup_file)
    if not src_backup.exists():
        raise FileNotFoundError(f"File backup tidak ditemukan: {src_backup}")

    # Validasi file SQLite valid
    test_conn = sqlite3.connect(str(src_backup))
    try:
        integrity = test_conn.execute("PRAGMA integrity_check;").fetchone()
        if not integrity or integrity[0] != "ok":
            raise ValueError("File backup gagal lolos uji integritas SQLite.")
    finally:
        test_conn.close()

    target = Path(db_path) if db_path else DB_PATH
    if target.exists():
        backup_database(label="pre_restore", db_path=target)

    if _engine is not None and db_path is None:
        _engine.dispose()
        _engine = None
        _SessionLocal = None

    # Gunakan SQLite online backup API untuk restore agar aman terhadap WAL lock di Windows
    src_conn = sqlite3.connect(str(src_backup))
    dst_conn = sqlite3.connect(str(target))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    init_db(db_path)
    logger.info("Restore database berhasil dari: %s", src_backup)
    return target
