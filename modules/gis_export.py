"""Modul pemetaan GIS interaktif (Folium) & ekspor spasial EPSG:4326 (CSV, GeoJSON, KML, KMZ, GeoPackage)."""
from __future__ import annotations

import zipfile
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import folium
import geopandas as gpd
import pandas as pd
import simplekml
from folium.plugins import MarkerCluster
from shapely.geometry import Point
from sqlalchemy.orm import Session

from config.settings import EXPORTS_DIR, ensure_directories
from database.models import Photo, TreeIndividual

SEMARANG_CENTER = (-6.9932, 110.4203)

PALETTE = [
    "#1B4332",
    "#2D6A4F",
    "#40916C",
    "#0284C7",
    "#7C3AED",
    "#D97706",
    "#DC2626",
    "#0D9488",
    "#BE185D",
    "#4F46E5",
]

STATUS_COLORS = {
    "Tervalidasi": "#15803D",
    "Identifikasi AI selesai": "#2563EB",
    "Perlu validasi": "#D97706",
    "Perlu identifikasi ulang": "#EA580C",
    "Tidak teridentifikasi": "#6B7280",
    "Gagal diproses": "#DC2626",
    "Belum diproses": "#94A3B8",
    "Sedang diproses": "#0EA5E9",
}

CONFIDENCE_COLORS = {
    "Keyakinan tinggi": "#15803D",
    "Keyakinan sedang": "#D97706",
    "Keyakinan rendah": "#DC2626",
    "Belum dapat dinilai": "#6B7280",
}


def get_georeferenced_trees(
    session: Session,
    project_id: int,
    nama_jalan: Optional[str] = None,
    status_filter: Optional[str] = None,
    species_filter: Optional[str] = None,
    exclude_mock: bool = True,
) -> List[TreeIndividual]:
    """Ambil hanya pohon yang memiliki koordinat valid (data tanpa koordinat tidak dipalsukan)."""
    q = session.query(TreeIndividual).filter(
        TreeIndividual.project_id == project_id,
        TreeIndividual.latitude.isnot(None),
        TreeIndividual.longitude.isnot(None),
    )
    if exclude_mock:
        q = q.filter(TreeIndividual.is_mock_test == False)  # noqa: E712
    if nama_jalan and nama_jalan != "Semua":
        q = q.filter(TreeIndividual.nama_jalan == nama_jalan)
    if status_filter and status_filter != "Semua":
        q = q.filter(TreeIndividual.status_validasi == status_filter)
    if species_filter and species_filter != "Semua":
        q = q.filter(
            (TreeIndividual.nama_lokal == species_filter)
            | (TreeIndividual.nama_ilmiah == species_filter)
        )
    return q.all()


def build_folium_map(
    session: Session,
    trees: List[TreeIndividual],
    color_by: str = "Status validasi",
    use_cluster: bool = True,
    basemap: str = "OpenStreetMap",
) -> folium.Map:
    """Bangun peta interaktif Folium dengan marker clustering dan pewarnaan dinamis."""
    if trees:
        avg_lat = sum(t.latitude for t in trees) / len(trees)
        avg_lon = sum(t.longitude for t in trees) / len(trees)
        center = (avg_lat, avg_lon)
        zoom = 14
    else:
        center = SEMARANG_CENTER
        zoom = 12

    tiles_arg = "OpenStreetMap"
    attr_arg = None
    if basemap == "CartoDB Positron":
        tiles_arg = "CartoDB positron"
    elif basemap == "Esri Satellite":
        tiles_arg = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
        attr_arg = "Tiles &copy; Esri"

    m = folium.Map(location=center, zoom_start=zoom, tiles=tiles_arg, attr=attr_arg)

    container = MarkerCluster(name="Persebaran Pohon").add_to(m) if use_cluster else m

    # Peta warna dinamis untuk kategori bebas (spesies, lokasi, sisi)
    cat_color_map: Dict[str, str] = {}

    def _pick_color(tree: TreeIndividual) -> str:
        if color_by == "Status validasi":
            return STATUS_COLORS.get(tree.status_validasi or "", "#475569")
        if color_by == "Tingkat keyakinan":
            return CONFIDENCE_COLORS.get(tree.tingkat_keyakinan or "", "#6B7280")
        if color_by == "Jenis pohon":
            key = tree.nama_lokal or tree.nama_ilmiah or "Belum teridentifikasi"
        elif color_by == "Lokasi survei":
            key = tree.nama_jalan or "Tanpa Lokasi"
        else:
            key = tree.sisi_trotoar or "Tanpa Sisi"
        if key not in cat_color_map:
            cat_color_map[key] = PALETTE[len(cat_color_map) % len(PALETTE)]
        return cat_color_map[key]

    # Ambil foto primer untuk referensi nama file pada popup
    photo_map: Dict[str, str] = {}
    t_ids = [t.id for t in trees]
    if t_ids:
        for p in session.query(Photo).filter(Photo.tree_id.in_(t_ids)).all():
            if p.tree_id not in photo_map or p.is_primary:
                photo_map[p.tree_id] = p.file_name

    for t in trees:
        color = _pick_color(t)
        popup_html = (
            f"<div style='font-family:sans-serif;min-width:220px;'>"
            f"<b>{t.kode_pohon or t.nomor_pohon or t.id[:8]}</b><br>"
            f"<b>Jenis:</b> {t.nama_lokal or '-'}<br>"
            f"<b>Ilmiah:</b> <i>{t.nama_ilmiah or '-'}</i><br>"
            f"<b>Lokasi:</b> {t.nama_jalan or '-'} ({t.sisi_trotoar or '-'})<br>"
            f"<b>Status:</b> {t.status_validasi}<br>"
            f"<b>Skor AI:</b> {f'{t.skor_ai:.1f}%' if t.skor_ai is not None else 'N/A'}<br>"
            f"<b>Koordinat:</b> {t.latitude:.6f}, {t.longitude:.6f}<br>"
            f"<b>Foto:</b> {photo_map.get(t.id, '-')}"
            f"</div>"
        )
        folium.CircleMarker(
            location=(t.latitude, t.longitude),
            radius=7,
            color=color,
            fill=True,
            fill_color=color,
            fill_opacity=0.85,
            popup=folium.Popup(popup_html, max_width=300),
            tooltip=f"{t.kode_pohon or t.nomor_pohon or 'Pohon'} - {t.nama_lokal or t.nama_ilmiah or 'Belum teridentifikasi'}",
        ).add_to(container)

    return m


def trees_to_geodataframe(trees: List[TreeIndividual]) -> gpd.GeoDataFrame:
    """Konversi daftar individu pohon berkoordinat ke GeoDataFrame EPSG:4326."""
    rows = []
    geoms = []
    for t in trees:
        if t.latitude is None or t.longitude is None:
            continue
        rows.append(
            {
                "id": t.id,
                "nomor_pohon": t.nomor_pohon or "",
                "kode_pohon": t.kode_pohon or "",
                "kecamatan": t.kecamatan or "",
                "kelurahan": t.kelurahan or "",
                "nama_jalan": t.nama_jalan or "",
                "segmen": t.segmen or "",
                "sisi_trotoar": t.sisi_trotoar or "",
                "nama_lokal": t.nama_lokal or "",
                "nama_ilmiah": t.nama_ilmiah or "",
                "genus": t.genus or "",
                "famili": t.famili or "",
                "latitude": float(t.latitude),
                "longitude": float(t.longitude),
                "sumber_koordinat": t.sumber_koordinat or "",
                "tanggal_survei": t.tanggal_survei or "",
                "skor_ai": float(t.skor_ai) if t.skor_ai is not None else None,
                "status_validasi": t.status_validasi or "",
                "kondisi_pohon": t.kondisi_pohon or "",
                "diameter_cm": t.diameter_batang,
                "tinggi_m": t.tinggi_pohon,
                "lebar_tajuk_m": t.lebar_tajuk,
                "nama_surveyor": t.nama_surveyor or "",
                "catatan": t.catatan or "",
            }
        )
        geoms.append(Point(float(t.longitude), float(t.latitude)))

    if not rows:
        return gpd.GeoDataFrame(
            columns=["id", "kode_pohon", "nama_lokal", "nama_ilmiah", "latitude", "longitude", "geometry"],
            geometry="geometry",
            crs="EPSG:4326",
        )
    return gpd.GeoDataFrame(rows, geometry=geoms, crs="EPSG:4326")


def export_spatial_data(
    session: Session,
    project_id: int,
    fmt: str,
    output_path: Optional[Path] = None,
    exclude_mock: bool = True,
) -> Path:
    """
    Ekspor data spasial EPSG:4326 ke format:
    - csv
    - geojson
    - kml
    - kmz
    - gpkg (GeoPackage)
    """
    ensure_directories()
    fmt_low = fmt.lower().strip()
    trees = get_georeferenced_trees(session, project_id, exclude_mock=exclude_mock)
    gdf = trees_to_geodataframe(trees)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    ext_map = {
        "csv": ".csv",
        "geojson": ".geojson",
        "kml": ".kml",
        "kmz": ".kmz",
        "gpkg": ".gpkg",
        "geopackage": ".gpkg",
    }
    ext = ext_map.get(fmt_low)
    if not ext:
        raise ValueError(f"Format GIS tidak didukung: {fmt}")

    if output_path is None:
        output_path = EXPORTS_DIR / f"Pohon_Semarang_EPSG4326_{ts}{ext}"
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if fmt_low == "csv":
        df = pd.DataFrame(gdf.drop(columns=["geometry"], errors="ignore"))
        df.to_csv(output_path, index=False, encoding="utf-8-sig")
    elif fmt_low == "geojson":
        gdf.to_file(output_path, driver="GeoJSON")
    elif fmt_low in ("gpkg", "geopackage"):
        gdf.to_file(output_path, driver="GPKG", layer="pohon_semarang")
    elif fmt_low in ("kml", "kmz"):
        kml = simplekml.Kml(name="Semarang Tree Inventory (EPSG:4326)")
        for t in trees:
            p = kml.newpoint(
                name=t.kode_pohon or t.nomor_pohon or t.id[:8],
                coords=[(float(t.longitude), float(t.latitude))],
                description=(
                    f"Nama Lokal: {t.nama_lokal or '-'}\n"
                    f"Nama Ilmiah: {t.nama_ilmiah or '-'}\n"
                    f"Lokasi: {t.nama_jalan or '-'} ({t.sisi_trotoar or '-'})\n"
                    f"Status: {t.status_validasi}\n"
                    f"Skor AI: {t.skor_ai if t.skor_ai is not None else 'N/A'}"
                ),
            )
            p.extendeddata.newdata(name="nama_lokal", value=t.nama_lokal or "")
            p.extendeddata.newdata(name="nama_ilmiah", value=t.nama_ilmiah or "")
            p.extendeddata.newdata(name="nama_jalan", value=t.nama_jalan or "")
            p.extendeddata.newdata(name="sisi_trotoar", value=t.sisi_trotoar or "")
            p.extendeddata.newdata(name="status_validasi", value=t.status_validasi or "")

        if fmt_low == "kml":
            kml.save(str(output_path))
        else:
            kml_str = kml.kml()
            with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("doc.kml", kml_str.encode("utf-8"))

    return output_path
