"""Halaman 3: Upload & Import Foto (Prioritas: Direct Local Folder Access untuk 20.000+ foto)."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

from config.settings import BASE_DIR, SISI_TROTOAR_OPTIONS
from database.db import get_session
from database.models import Photo
from modules.image_processor import (
    count_local_images,
    import_timemark_tabular,
    import_zip_archive,
    save_uploaded_files,
    scan_and_register_local_folder,
)
from utils.helpers import format_file_size, open_windows_folder_picker


def render(project_id: int) -> None:
    st.markdown("## Upload & Import Foto Survei")
    st.caption(
        "Mendukung pemindaian langsung folder lokal Windows (20.000+ foto tanpa menyalin file asli), "
        "upload file/ZIP, serta import laporan Excel Timemark & CSV."
    )

    tab_folder, tab_upload, tab_zip, tab_tabular, tab_list = st.tabs(
        [
            "📂 Akses Folder Lokal (Rekomendasi)",
            "🖼️ Upload Foto",
            "📦 Import ZIP",
            "📊 Import Excel Timemark / CSV",
            "📋 Daftar Foto Terdaftar",
        ]
    )

    # -------------------------------------------------------------------------
    # TAB 1: DIRECT LOCAL FOLDER ACCESS (MASSIVE BULK PHOTO PROCESSING)
    # -------------------------------------------------------------------------
    with tab_folder:
        st.subheader("Direct Local Folder Access & Recursive Scanning")
        is_windows = sys.platform == "win32"
        if not is_windows:
            st.warning(
                "Anda sedang menjalankan aplikasi di **Server Cloud (Linux)**. "
                "Server cloud tidak dapat membaca folder lokal di komputer Windows Anda (`D:\\...`). "
                "Untuk mengunggah banyak foto atau satu folder sekaligus di versi cloud:\n"
                "- Gunakan tab **📦 Import ZIP**: klik kanan folder foto Anda di Windows → **Compress to ZIP** → upload di tab Import ZIP (nama subfolder jalan/sisi tetap terdeteksi otomatis).\n"
                "- Atau gunakan tab **🖼️ Upload Foto** dan pilih banyak foto sekaligus (`Ctrl + A`)."
            )
        else:
            st.info(
                "Foto tetap berada di lokasi asli komputer Anda (referensi path lokal). "
                "Aplikasi hanya membuat thumbnail ringan sehingga aman untuk puluhan ribu foto."
            )

        default_sample = BASE_DIR / "foto_pohon"
        if "local_folder_path" not in st.session_state:
            st.session_state["local_folder_path"] = (
                str(default_sample) if default_sample.exists() else ""
            )

        col_path, col_btn = st.columns([4, 1])
        with col_btn:
            st.write("")
            st.write("")
            if st.button("📁 Pilih Folder (Explorer)", use_container_width=True, disabled=not is_windows):
                picked = open_windows_folder_picker(
                    initial_dir=st.session_state.get("local_folder_path") or str(BASE_DIR)
                )
                if picked:
                    st.session_state["local_folder_path"] = picked
                    st.rerun()
                else:
                    st.warning("Tidak ada folder yang dipilih atau dialog Explorer dibatalkan.")

        with col_path:
            folder_input = st.text_input(
                "Path Folder Foto Lokal",
                value=st.session_state.get("local_folder_path", ""),
                placeholder=r"Contoh: D:\pendataan-pohon\foto_pohon",
            )
            st.session_state["local_folder_path"] = folder_input

        c_opt1, c_opt2, c_opt3 = st.columns(3)
        recursive = c_opt1.checkbox("Pindai subfolder secara rekursif", value=True)
        make_thumb = c_opt2.checkbox("Buat thumbnail otomatis", value=True)
        compute_hash = c_opt3.checkbox("Hitung hash duplikasi (SHA256 & pHash)", value=True)

        c_ov1, c_ov2 = st.columns(2)
        override_jalan = c_ov1.text_input(
            "Timpa Nama Jalan (opsional — kosongkan untuk deteksi otomatis dari nama subfolder)",
            value="",
        )
        override_sisi = c_ov2.selectbox(
            "Timpa Sisi Trotoar (opsional — kosongkan untuk deteksi subfolder / atur nanti)",
            options=["(Otomatis / Kosongkan)"] + SISI_TROTOAR_OPTIONS,
        )

        col_act1, col_act2 = st.columns(2)
        if col_act1.button("🔍 Cek Isi Folder", use_container_width=True):
            p = Path(folder_input.strip())
            if not folder_input.strip() or not p.exists():
                st.error("Folder tidak ditemukan. Periksa path folder Anda.")
            else:
                with st.spinner("Menghitung foto di folder..."):
                    summary = count_local_images(p, recursive=recursive)
                st.success(f"Ditemukan **{summary['total']:,} foto** pada **{len(summary['by_folder'])} folder**.")
                if summary["by_folder"]:
                    df_sub = pd.DataFrame(
                        [
                            {"Subfolder": k, "Jumlah Foto": v}
                            for k, v in summary["by_folder"].items()
                        ]
                    )
                    st.dataframe(df_sub, use_container_width=True, hide_index=True)

        if col_act2.button("🚀 Pindai & Daftarkan Semua Foto", type="primary", use_container_width=True):
            p = Path(folder_input.strip())
            if not folder_input.strip() or not p.exists():
                st.error("Folder tidak ditemukan.")
            else:
                prog = st.progress(0.0)
                status_box = st.empty()

                def _cb(idx: int, total: int, fname: str):
                    if total > 0 and (idx % 5 == 0 or idx == total):
                        prog.progress(min(1.0, idx / total))
                        status_box.caption(f"Memproses {idx:,}/{total:,}: {fname}")

                with get_session() as session:
                    res = scan_and_register_local_folder(
                        session=session,
                        project_id=project_id,
                        root_folder=p,
                        recursive=recursive,
                        override_jalan=override_jalan.strip() or None,
                        override_sisi=None if override_sisi.startswith("(") else override_sisi,
                        make_thumbnail=make_thumb,
                        compute_hashes=compute_hash,
                        progress_callback=_cb,
                    )
                prog.progress(1.0)
                st.success(
                    f"Pemindaian selesai! Ditemukan: **{res['total_found']:,}**, "
                    f"Baru didaftarkan: **{res['added']:,}**, "
                    f"Sudah ada sebelumnya (dilewati): **{res['skipped_existing']:,}**, "
                    f"Gagal: **{res['errors']:,}**."
                )

    # -------------------------------------------------------------------------
    # TAB 2: UPLOAD SATU / BANYAK FOTO
    # -------------------------------------------------------------------------
    with tab_upload:
        st.subheader("Upload Satu atau Banyak Foto")
        uploaded = st.file_uploader(
            "Pilih foto survei (JPG, JPEG, PNG, WEBP, HEIC)",
            type=["jpg", "jpeg", "png", "webp", "heic"],
            accept_multiple_files=True,
        )
        u1, u2 = st.columns(2)
        u_jalan = u1.text_input("Nama Ruas Jalan / Lokasi", key="up_jalan")
        u_sisi = u2.selectbox("Sisi Trotoar", options=[""] + SISI_TROTOAR_OPTIONS, key="up_sisi")

        if uploaded:
            st.caption(f"Dipilih {len(uploaded)} file.")
            if st.button("Simpan & Daftarkan Foto", type="primary"):
                with st.spinner("Menyimpan dan membaca EXIF foto..."):
                    with get_session() as session:
                        res = save_uploaded_files(
                            session=session,
                            project_id=project_id,
                            uploaded_files=uploaded,
                            nama_jalan=u_jalan.strip(),
                            sisi_trotoar=u_sisi,
                        )
                st.success(
                    f"Selesai! Ditambahkan: {res['added']}, Dilewati: {res['skipped']}, Gagal: {res['errors']}."
                )

    # -------------------------------------------------------------------------
    # TAB 3: IMPORT ZIP
    # -------------------------------------------------------------------------
    with tab_zip:
        st.subheader("Import Arsip ZIP Dokumentasi Survei")
        zip_file = st.file_uploader("Upload file .zip berisi folder/foto survei", type=["zip"])
        z1, z2 = st.columns(2)
        z_jalan = z1.text_input("Timpa Nama Jalan (opsional)", key="zip_jalan")
        z_sisi = z2.selectbox("Timpa Sisi Trotoar (opsional)", options=[""] + SISI_TROTOAR_OPTIONS, key="zip_sisi")
        if zip_file and st.button("Ekstrak & Daftarkan ZIP", type="primary"):
            with st.spinner("Mengekstrak arsip ZIP dan membaca metadata..."):
                with get_session() as session:
                    res = import_zip_archive(
                        session=session,
                        project_id=project_id,
                        zip_path_or_buffer=zip_file,
                        override_jalan=z_jalan.strip() or None,
                        override_sisi=z_sisi or None,
                    )
            st.success(
                f"Import ZIP selesai! Ditemukan: {res['total_found']}, "
                f"Baru: {res['added']}, Sudah ada: {res['skipped_existing']}."
            )

    # -------------------------------------------------------------------------
    # TAB 4: IMPORT EXCEL TIMEMARK / CSV
    # -------------------------------------------------------------------------
    with tab_tabular:
        st.subheader("Import Excel Report Timemark atau CSV Survei Sebelumnya")
        st.caption(
            "Data Excel Timemark yang cocok dengan nama file foto akan menjadi prioritas sumber data #1."
        )
        tab_file = st.file_uploader("Upload file Excel (.xlsx/.xls) atau CSV (.csv)", type=["xlsx", "xls", "csv"])
        if tab_file and st.button("Import Data Tabular", type="primary"):
            is_csv = tab_file.name.lower().endswith(".csv")
            with st.spinner("Mencocokkan dan mengimpor data..."):
                with get_session() as session:
                    res = import_timemark_tabular(
                        session=session,
                        project_id=project_id,
                        file_path_or_buffer=tab_file,
                        is_csv=is_csv,
                    )
            st.success(
                f"Import selesai! Baris diproses: {res['rows']}, "
                f"Cocok dengan foto terdaftar: {res['matched_photos']}, "
                f"Individu pohon baru dibuat: {res['created_trees']}."
            )

    # -------------------------------------------------------------------------
    # TAB 5: DAFTAR FOTO & PREVIEW
    # -------------------------------------------------------------------------
    with tab_list:
        with get_session() as session:
            total_p = session.query(Photo).filter(Photo.project_id == project_id).count()
            page_size = 50
            total_pages = max(1, (total_p + page_size - 1) // page_size)
            page_no = st.number_input("Halaman", min_value=1, max_value=total_pages, value=1)
            photos = (
                session.query(Photo)
                .filter(Photo.project_id == project_id)
                .order_by(Photo.created_at.desc())
                .offset((page_no - 1) * page_size)
                .limit(page_size)
                .all()
            )

        st.caption(f"Menampilkan {len(photos)} dari total {total_p:,} foto terdaftar.")
        if photos:
            df_p = pd.DataFrame(
                [
                    {
                        "Nama File": p.file_name,
                        "Subfolder": p.relative_folder,
                        "Ukuran": format_file_size(p.file_size),
                        "Mode": p.storage_mode,
                        "EXIF Lat": p.exif_lat,
                        "EXIF Lon": p.exif_lon,
                        "Status OCR": "Selesai" if p.ocr_processed else "Belum",
                        "Status AI": p.processing_status,
                    }
                    for p in photos
                ]
            )
            st.dataframe(df_p, use_container_width=True, hide_index=True)

            st.subheader("Preview Cepat Thumbnail")
            cols = st.columns(5)
            for idx, p in enumerate(photos[:15]):
                with cols[idx % 5]:
                    img_show = p.thumbnail_path if p.thumbnail_path and Path(p.thumbnail_path).exists() else p.original_path
                    if img_show and Path(img_show).exists():
                        st.image(img_show, caption=p.file_name[:28], use_container_width=True)
