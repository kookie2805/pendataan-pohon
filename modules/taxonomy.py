"""Database referensi taksonomi pohon perkotaan Indonesia (khususnya Kota Semarang)."""
from __future__ import annotations

from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from database.models import SpeciesReference

# Nomenklatur diverifikasi terhadap Plants of the World Online (POWO), GBIF, dan Catalogue of Life
DEFAULT_SEMARANG_SPECIES: List[Dict[str, str]] = [
    {
        "nama_lokal": "Angsana",
        "nama_ilmiah": "Pterocarpus indicus",
        "sinonim": "Lingoum indicum, Pterocarpus pallidus",
        "genus": "Pterocarpus",
        "famili": "Fabaceae",
        "karakteristik": "Tajuk lebar memayung, daun majemuk menyirip gasal, kulit batang beralur cokelat keabuan, bunga kuning harum, buah polong bersayap bundar.",
    },
    {
        "nama_lokal": "Trembesi",
        "nama_ilmiah": "Samanea saman",
        "sinonim": "Albizia saman, Pithecellobium saman, Mimosa saman",
        "genus": "Samanea",
        "famili": "Fabaceae",
        "karakteristik": "Tajuk sangat lebar seperti payung, daun majemuk menyirip ganda dua yang mengatup saat sore, kulit batang kasar gelap, bunga merah muda-putih seperti kuas.",
    },
    {
        "nama_lokal": "Mahoni",
        "nama_ilmiah": "Swietenia macrophylla",
        "sinonim": "Swietenia candollei, Swietenia krukovii",
        "genus": "Swietenia",
        "famili": "Meliaceae",
        "karakteristik": "Batang lurus tinggi, kulit beralur gelap, daun majemuk menyirip genap dengan anak daun besar, buah kapsul berkayu cokelat besar seperti pir terbalik.",
    },
    {
        "nama_lokal": "Mahoni daun kecil",
        "nama_ilmiah": "Swietenia mahagoni",
        "sinonim": "Cedrela mahagoni",
        "genus": "Swietenia",
        "famili": "Meliaceae",
        "karakteristik": "Mirip Swietenia macrophylla namun anak daun lebih kecil dan sempit, buah kapsul berkayu lebih kecil.",
    },
    {
        "nama_lokal": "Ketapang",
        "nama_ilmiah": "Terminalia catappa",
        "sinonim": "Badamia commersonii, Terminalia procera",
        "genus": "Terminalia",
        "famili": "Combretaceae",
        "karakteristik": "Percabangan bertingkat horizontal (pagoda), daun tunggal besar bulat telur sungsang yang memerah sebelum gugur, buah pipih bersayap.",
    },
    {
        "nama_lokal": "Ketapang kencana",
        "nama_ilmiah": "Terminalia mantaly",
        "sinonim": "Terminalia neotaliala",
        "genus": "Terminalia",
        "famili": "Combretaceae",
        "karakteristik": "Percabangan sangat rapi mendatar bertingkat seperti payung berlapis, daun kecil-kecil mengumpul di ujung ranting, hijau terang.",
    },
    {
        "nama_lokal": "Tanjung",
        "nama_ilmiah": "Mimusops elengi",
        "sinonim": "Kaukenia elengi, Mimusops javensis",
        "genus": "Mimusops",
        "famili": "Sapotaceae",
        "karakteristik": "Tajuk bulat rimbun dan rapat, daun tunggal hijau tua mengilap tepi sedikit bergelombang, bunga putih krem kecil sangat harum, buah oranye kecil.",
    },
    {
        "nama_lokal": "Glodokan tiang",
        "nama_ilmiah": "Monoon longifolium",
        "sinonim": "Polyalthia longifolia, Uvaria longifolia",
        "genus": "Monoon",
        "famili": "Annonaceae",
        "karakteristik": "Tajuk ramping kolumnar/piramidal tegak, cabang pendek menjuntai, daun tunggal memanjang lanset dengan tepi bergelombang khas.",
    },
    {
        "nama_lokal": "Beringin",
        "nama_ilmiah": "Ficus benjamina",
        "sinonim": "Ficus nitida, Ficus comosa",
        "genus": "Ficus",
        "famili": "Moraceae",
        "karakteristik": "Tajuk sangat rimbun, memiliki akar gantung, getah putih susu, daun tunggal lonjong kecil ujung meruncing mengilap, buah ara kecil.",
    },
    {
        "nama_lokal": "Kersen",
        "nama_ilmiah": "Muntingia calabura",
        "sinonim": "Muntingia rosea",
        "genus": "Muntingia",
        "famili": "Muntingiaceae",
        "karakteristik": "Percabangan mendatar rindang, daun tunggal berseling tepi bergerigi sedikit lengket/berbulu halus, bunga putih kecil, buah buni bulat merah manis.",
    },
    {
        "nama_lokal": "Mangga",
        "nama_ilmiah": "Mangifera indica",
        "sinonim": "Mangifera domestica",
        "genus": "Mangifera",
        "famili": "Anacardiaceae",
        "karakteristik": "Tajuk kubah padat, daun tunggal lanset memanjang hijau tua (daun muda kemerahan/kecokelatan), bau getah khas, buah batu berdaging.",
    },
    {
        "nama_lokal": "Asam jawa",
        "nama_ilmiah": "Tamarindus indica",
        "sinonim": "Tamarindus officinalis",
        "genus": "Tamarindus",
        "famili": "Fabaceae",
        "karakteristik": "Batang kekar beralur kasar, tajuk lebar rimbun, daun majemuk menyirip genap dengan banyak anak daun kecil lonjong, buah polong cokelat melengkung.",
    },
    {
        "nama_lokal": "Flamboyan",
        "nama_ilmiah": "Delonix regia",
        "sinonim": "Poinciana regia",
        "genus": "Delonix",
        "famili": "Fabaceae",
        "karakteristik": "Tajuk melebar memayung, daun majemuk menyirip ganda dua sangat halus seperti pakis, bunga besar merah-oranye mencolok, polong panjang pipih berkayu.",
    },
    {
        "nama_lokal": "Tabebuya",
        "nama_ilmiah": "Handroanthus chrysotrichus",
        "sinonim": "Tabebuia chrysotricha, Tabebuia rosea, Handroanthus impetiginosus, Tabebuia spp.",
        "genus": "Handroanthus",
        "famili": "Bignoniaceae",
        "karakteristik": "Daun majemuk menjari beranak daun 5, bunga berbentuk terompet mencolok (kuning, merah muda, putih) mekar serempak musiman.",
    },
    {
        "nama_lokal": "Bungur",
        "nama_ilmiah": "Lagerstroemia speciosa",
        "sinonim": "Lagerstroemia flos-reginae, Munchausia speciosa",
        "genus": "Lagerstroemia",
        "famili": "Lythraceae",
        "karakteristik": "Kulit batang halus agak mengelupas abu-kecokelatan, daun tunggal lonjong berhadapan, malai bunga ungu-merah muda di ujung ranting, buah kapsul berkayu.",
    },
    {
        "nama_lokal": "Nyamplung",
        "nama_ilmiah": "Calophyllum inophyllum",
        "sinonim": "Balsamaria inophyllum",
        "genus": "Calophyllum",
        "famili": "Calophyllaceae",
        "karakteristik": "Daun tunggal tebal mengilap dengan tulang daun sejajar rapat yang sangat khas, getah kekuningan, bunga putih harum, buah bulat hijau berkulit keras.",
    },
    {
        "nama_lokal": "Jati",
        "nama_ilmiah": "Tectona grandis",
        "sinonim": "Theka grandis",
        "genus": "Tectona",
        "famili": "Lamiaceae",
        "karakteristik": "Daun tunggal sangat lebar berhadapan bertekstur kasar seperti amplas (gugur di musim kemarau), batang lurus beralur, malai bunga putih besar di pucuk.",
    },
    {
        "nama_lokal": "Akasia",
        "nama_ilmiah": "Acacia auriculiformis",
        "sinonim": "Racosperma auriculiforme, Acacia mangium, Acacia spp.",
        "genus": "Acacia",
        "famili": "Fabaceae",
        "karakteristik": "Filodia (daun semu) melengkung seperti sabit dengan tulang sejajar, bunga bulir kuning, polong melingkar/terpilin saat tua.",
    },
    {
        "nama_lokal": "Johar",
        "nama_ilmiah": "Senna siamea",
        "sinonim": "Cassia siamea, Sciacassia siamea",
        "genus": "Senna",
        "famili": "Fabaceae",
        "karakteristik": "Daun majemuk menyirip genap hijau tua agak mengilap, malai bunga kuning cerah di ujung cabang, polong pipih panjang menggantung berkelompok.",
    },
    {
        "nama_lokal": "Kiara payung",
        "nama_ilmiah": "Filicium decipiens",
        "sinonim": "Rhus decipiens",
        "genus": "Filicium",
        "famili": "Sapindaceae",
        "karakteristik": "Tajuk bulat kompak sangat rindang seperti payung, daun majemuk menyirip dengan rakis bersayap khas, hijau tua mengilap.",
    },
    {
        "nama_lokal": "Pule",
        "nama_ilmiah": "Alstonia scholaris",
        "sinonim": "Echites scholaris, Pala scholaris",
        "genus": "Alstonia",
        "famili": "Apocynaceae",
        "karakteristik": "Percabangan berkarang (verticillate) bertingkat, daun berkarang 4-8 helai per buku, getah putih melimpah, buah polong ganda sangat panjang ramping.",
    },
    {
        "nama_lokal": "Sukun",
        "nama_ilmiah": "Artocarpus altilis",
        "sinonim": "Artocarpus communis, Artocarpus incisus",
        "genus": "Artocarpus",
        "famili": "Moraceae",
        "karakteristik": "Daun sangat besar berlekuk menjari dalam, hijau tua mengilap, getah putih, buah semu bulat besar hijau kekuningan tanpa biji.",
    },
    {
        "nama_lokal": "Nangka",
        "nama_ilmiah": "Artocarpus heterophyllus",
        "sinonim": "Artocarpus integrifolius",
        "genus": "Artocarpus",
        "famili": "Moraceae",
        "karakteristik": "Daun tunggal kaku lonjong hijau tua mengilap, getah putih lengket, buah majemuk besar berduri tumpul tumbuh langsung pada batang/cabang utama (kauliflori).",
    },
    {
        "nama_lokal": "Sawo kecik",
        "nama_ilmiah": "Manilkara kauki",
        "sinonim": "Mimusops kauki, Achras dissecta",
        "genus": "Manilkara",
        "famili": "Sapotaceae",
        "karakteristik": "Tajuk bulat padat, daun tunggal bulat telur sungsang mengumpul di ujung ranting dengan permukaan bawah keperakan, buah lonjong merah kecokelatan.",
    },
    {
        "nama_lokal": "Dadap",
        "nama_ilmiah": "Erythrina variegata",
        "sinonim": "Erythrina indica, Erythrina subumbrans, Erythrina spp.",
        "genus": "Erythrina",
        "famili": "Fabaceae",
        "karakteristik": "Batang/cabang sering berduri tempel kecil, daun majemuk beranak daun 3 lebar, bunga merah cerah mencolok berkelompok.",
    },
    {
        "nama_lokal": "Waru",
        "nama_ilmiah": "Hibiscus tiliaceus",
        "sinonim": "Talipariti tiliaceum",
        "genus": "Hibiscus",
        "famili": "Malvaceae",
        "karakteristik": "Daun tunggal berbentuk jantung lebar dengan bagian bawah agak keabu-abuan, bunga kuning dengan pusat merah marun yang berubah oranye menjelang sore.",
    },
    {
        "nama_lokal": "Mimba",
        "nama_ilmiah": "Azadirachta indica",
        "sinonim": "Melia azadirachta, Antelaea azadirachta",
        "genus": "Azadirachta",
        "famili": "Meliaceae",
        "karakteristik": "Daun majemuk menyirip dengan anak daun tepi bergerigi dan bentuk agak melengkung asimetris, bunga putih kecil harum, buah zaitun kecil kekuningan.",
    },
    {
        "nama_lokal": "Kamboja",
        "nama_ilmiah": "Plumeria rubra",
        "sinonim": "Plumeria acuminata, Plumeria obtusa, Plumeria spp.",
        "genus": "Plumeria",
        "famili": "Apocynaceae",
        "karakteristik": "Cabang tebal menggarpu berkayu lunak dengan getah putih, daun tunggal tebal mengumpul di ujung cabang, bunga 5 mahkota harum (putih, kuning, merah muda).",
    },
    {
        "nama_lokal": "Cemara",
        "nama_ilmiah": "Casuarina equisetifolia",
        "sinonim": "Casuarina junghuhniana, Casuarina spp.",
        "genus": "Casuarina",
        "famili": "Casuarinaceae",
        "karakteristik": "Ranting hijau beruas halus menyerupai jarum pinus, tajuk kerucut/tidak beraturan, buah kerucut kecil berkayu.",
    },
    {
        "nama_lokal": "Palem raja",
        "nama_ilmiah": "Roystonea regia",
        "sinonim": "Oreodoxa regia, Palma elata",
        "genus": "Roystonea",
        "famili": "Arecaceae",
        "karakteristik": "Batang tunggal tinggi halus abu-abu keputihan agak menggembung di tengah, pelepah daun hijau mengilap membentuk crownshaft, daun menyirip melengkung anggun.",
    },
]


def seed_default_species(session: Session) -> int:
    """Isi database referensi awal apabila tabel masih kosong."""
    if session.query(SpeciesReference).count() > 0:
        return 0
    inserted = 0
    for item in DEFAULT_SEMARANG_SPECIES:
        session.add(
            SpeciesReference(
                nama_lokal=item["nama_lokal"],
                nama_ilmiah=item["nama_ilmiah"],
                sinonim=item["sinonim"],
                genus=item["genus"],
                famili=item["famili"],
                karakteristik=item["karakteristik"],
                umum_di_semarang=True,
                sumber_taksonomi="POWO / GBIF / Catalogue of Life",
            )
        )
        inserted += 1
    session.flush()
    return inserted


def match_species_reference(
    session: Session,
    scientific_name: Optional[str] = None,
    genus: Optional[str] = None,
) -> Optional[SpeciesReference]:
    """Cocokkan hasil nama ilmiah atau sinonim AI dengan referensi lokal Indonesia."""
    if not scientific_name and not genus:
        return None
    refs = session.query(SpeciesReference).all()
    sci_norm = (scientific_name or "").strip().lower()
    # Ambil binomial (2 kata pertama) agar author citation tidak mengganggu pencocokan
    sci_parts = sci_norm.split()
    sci_binomial = " ".join(sci_parts[:2]) if len(sci_parts) >= 2 else sci_norm

    # 1. Exact match nama ilmiah atau binomial
    for ref in refs:
        ref_sci = ref.nama_ilmiah.strip().lower()
        if sci_norm == ref_sci or sci_binomial == ref_sci:
            return ref

    # 2. Match sinonim
    for ref in refs:
        syns = [s.strip().lower() for s in (ref.sinonim or "").split(",") if s.strip()]
        if sci_norm in syns or sci_binomial in syns:
            return ref

    # 3. Match genus untuk entri spp. (misal Tabebuia spp., Acacia spp., Plumeria spp.)
    g_norm = (genus or (sci_parts[0] if sci_parts else "")).strip().lower()
    if g_norm:
        for ref in refs:
            if (ref.genus or "").strip().lower() == g_norm:
                if "spp." in (ref.sinonim or "").lower() or "spp." in ref.nama_ilmiah.lower():
                    return ref
    return None


def list_species_references(session: Session, search: str = "") -> List[SpeciesReference]:
    q = session.query(SpeciesReference)
    if search.strip():
        like = f"%{search.strip()}%"
        q = q.filter(
            (SpeciesReference.nama_lokal.ilike(like))
            | (SpeciesReference.nama_ilmiah.ilike(like))
            | (SpeciesReference.sinonim.ilike(like))
            | (SpeciesReference.famili.ilike(like))
        )
    return q.order_by(SpeciesReference.nama_lokal.asc()).all()
