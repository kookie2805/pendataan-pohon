"""Halaman 14: Settings (API Key Aman, Ambang Keyakinan, Batch, Privasi, Mode Offline, Backup & Restore)."""
from __future__ import annotations

import tempfile
from pathlib import Path

import streamlit as st

from config.settings import (
    BACKUPS_DIR,
    get_bool_setting,
    get_float_setting,
    get_int_setting,
    get_setting,
    mask_secret,
    save_env_settings,
)
from database.db import backup_database, restore_database
from modules.gemini_api import test_gemini_connection
from modules.plantnet_api import test_plantnet_connection


def render(project_id: int) -> None:
    st.markdown("## Pengaturan Aplikasi & Keamanan (Settings)")
    st.caption("Konfigurasi API key disimpan lokal di file `.env` dan tidak pernah ditampilkan di log.")

    tab_api, tab_rules, tab_backup = st.tabs(
        ["🔑 API Key & Mode Offline", "⚙️ Ambang Keyakinan & Privasi", "💾 Backup & Restore Database"]
    )

    # -------------------------------------------------------------------------
    # TAB 1: API KEYS & OFFLINE MODE
    # -------------------------------------------------------------------------
    with tab_api:
        curr_pn = get_setting("PLANTNET_API_KEY", "")
        curr_gem = get_setting("GEMINI_API_KEY", "")
        curr_proj = get_setting("PLANTNET_PROJECT", "all")
        curr_model = get_setting("GEMINI_MODEL", "gemini-2.5-flash")
        curr_offline = get_bool_setting("OFFLINE_MODE", False)

        st.markdown(f"Status Pl@ntNet API Key saat ini: `{mask_secret(curr_pn)}`")
        st.markdown(f"Status Gemini API Key saat ini: `{mask_secret(curr_gem)}`")

        with st.form("form_api_settings"):
            pn_in = st.text_input(
                "Pl@ntNet API Key (biarkan kosong jika tidak ingin mengubah)",
                value="",
                type="password",
                placeholder="Masukkan API key dari https://my.plantnet.org/",
            )
            pn_proj = st.text_input("Pl@ntNet Flora Project", value=curr_proj or "all")
            gem_in = st.text_input(
                "Gemini Vision API Key — Opsional (biarkan kosong jika tidak mengubah)",
                value="",
                type="password",
                placeholder="Masukkan API key dari Google AI Studio",
            )
            gem_model = st.text_input("Model Gemini Vision", value=curr_model or "gemini-2.5-flash")
            offline_in = st.checkbox(
                "Aktifkan Mode Offline (kelola database, OCR, validasi, dan rekapitulasi tanpa memanggil API eksternal)",
                value=curr_offline,
            )

            if st.form_submit_button("💾 Simpan Pengaturan API", type="primary"):
                updates = {
                    "PLANTNET_PROJECT": pn_proj.strip() or "all",
                    "GEMINI_MODEL": gem_model.strip() or "gemini-2.5-flash",
                    "OFFLINE_MODE": offline_in,
                }
                if pn_in.strip():
                    updates["PLANTNET_API_KEY"] = pn_in.strip()
                if gem_in.strip():
                    updates["GEMINI_API_KEY"] = gem_in.strip()
                save_env_settings(updates)
                st.success("Pengaturan API berhasil disimpan ke file `.env`.")
                st.rerun()

        c1, c2 = st.columns(2)
        if c1.button("🔌 Uji Koneksi Pl@ntNet API", use_container_width=True):
            with st.spinner("Menguji koneksi Pl@ntNet..."):
                ok, msg = test_plantnet_connection()
            if ok:
                st.success(msg)
            else:
                st.error(msg)

        if c2.button("🔌 Uji Koneksi Gemini Vision API", use_container_width=True):
            with st.spinner("Menguji koneksi Gemini Vision..."):
                ok, msg = test_gemini_connection()
            if ok:
                st.success(msg)
            else:
                st.error(msg)

    # -------------------------------------------------------------------------
    # TAB 2: AMBANG KEYAKINAN, BATCH & PRIVASI
    # -------------------------------------------------------------------------
    with tab_rules:
        st.caption(
            "Ambang skor di bawah ini adalah aturan penyaringan internal yang dapat disesuaikan, "
            "bukan standar ilmiah baku. Seluruh hasil AI tetap memerlukan validasi pengguna."
        )
        with st.form("form_rules"):
            r1, r2 = st.columns(2)
            high_t = r1.number_input(
                "Ambang Keyakinan Tinggi (%)",
                min_value=50.0,
                max_value=100.0,
                value=get_float_setting("CONFIDENCE_HIGH_THRESHOLD", 85.0),
            )
            med_t = r2.number_input(
                "Ambang Keyakinan Sedang (%)",
                min_value=10.0,
                max_value=95.0,
                value=get_float_setting("CONFIDENCE_MEDIUM_THRESHOLD", 60.0),
            )

            b1, b2, b3 = st.columns(3)
            conc = b1.number_input("Default Batch Concurrency", 1, 8, get_int_setting("BATCH_CONCURRENCY", 2))
            rpm = b2.number_input("Rate Limit Pl@ntNet (req/menit)", 5, 120, get_int_setting("PLANTNET_RATE_LIMIT_PER_MIN", 30))
            tout = b3.number_input("Request Timeout (detik)", 10, 120, get_int_setting("API_REQUEST_TIMEOUT", 30))

            strip_exif = st.checkbox(
                "Hapus metadata EXIF/GPS pada salinan sementara sebelum dikirim ke API eksternal",
                value=get_bool_setting("STRIP_EXIF_BEFORE_API", True),
            )
            mask_wm = st.checkbox(
                "Potong/masking area watermark bawah pada salinan sementara sebelum dikirim ke API eksternal",
                value=get_bool_setting("MASK_WATERMARK_BEFORE_API", True),
            )
            wm_ratio = st.slider(
                "Proporsi area watermark bawah yang dipotong saat kirim API",
                0.10,
                0.35,
                get_float_setting("WATERMARK_BOTTOM_RATIO", 0.22),
            )

            if st.form_submit_button("💾 Simpan Aturan & Privasi", type="primary"):
                save_env_settings(
                    {
                        "CONFIDENCE_HIGH_THRESHOLD": high_t,
                        "CONFIDENCE_MEDIUM_THRESHOLD": med_t,
                        "BATCH_CONCURRENCY": int(conc),
                        "PLANTNET_RATE_LIMIT_PER_MIN": int(rpm),
                        "API_REQUEST_TIMEOUT": int(tout),
                        "STRIP_EXIF_BEFORE_API": strip_exif,
                        "MASK_WATERMARK_BEFORE_API": mask_wm,
                        "WATERMARK_BOTTOM_RATIO": wm_ratio,
                    }
                )
                st.success("Pengaturan aturan & privasi berhasil disimpan.")

    # -------------------------------------------------------------------------
    # TAB 3: BACKUP & RESTORE DATABASE
    # -------------------------------------------------------------------------
    with tab_backup:
        st.subheader("Backup Database SQLite")
        b_label = st.text_input("Label Backup", value="manual")
        if st.button("💾 Buat Backup Database Sekarang", type="primary"):
            try:
                bp = backup_database(label=b_label)
                st.success(f"Backup berhasil dibuat: `{bp.name}`")
            except Exception as exc:
                st.error(f"Gagal membuat backup: {exc}")

        backups = sorted(BACKUPS_DIR.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
        if backups:
            st.markdown("**Daftar File Backup Tersimpan:**")
            for b in backups[:10]:
                c1, c2 = st.columns([3, 1])
                c1.write(f"`{b.name}` ({b.stat().st_size / 1024:.1f} KB)")
                with open(b, "rb") as f:
                    c2.download_button("Unduh", data=f.read(), file_name=b.name, key=f"dl_{b.name}")

        st.divider()
        st.subheader("Restore Database dari File Backup")
        st.warning(
            "Restore akan mengganti database aktif dengan file backup yang dipilih. "
            "Sistem otomatis membuat backup pengaman sebelum restore dilakukan."
        )
        up_bk = st.file_uploader("Upload file backup (.db)", type=["db"])
        conf_res = st.checkbox("Saya memahami dan menyetujui proses restore database.")
        if up_bk and st.button("♻️ Jalankan Restore Database", disabled=not conf_res):
            with tempfile.NamedTemporaryFile(delete=False, suffix=".db") as tmp:
                tmp.write(up_bk.getbuffer())
                tmp_p = Path(tmp.name)
            try:
                restore_database(tmp_p)
                st.success("Database berhasil dipulihkan! Memuat ulang aplikasi...")
                st.rerun()
            except Exception as exc:
                st.error(f"Gagal restore database: {exc}")
