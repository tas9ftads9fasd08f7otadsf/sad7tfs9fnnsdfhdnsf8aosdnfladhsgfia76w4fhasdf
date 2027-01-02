"""The countries whose raw map data raw.py copies to Drive: each one's files and its Drive folder."""

import importlib.util
import os
import sys
from dataclasses import dataclass

_HERE = os.path.dirname(os.path.abspath(__file__))


def load(name, path):
    """workers/*.py can't be imported normally because of the dash in the name."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, os.path.join(_HERE, path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


austria = load("drive_austria", "austria.py")
czech = load("drive_czech", "czech.py")
poland = load("drive_poland", "poland.py")
italy = load("drive_italy", "italy.py")
swiss = load("drive_swiss", "swiss.py")
southtyrol = load("drive_southtyrol", "southtyrol.py")
france = load("drive_france", "france.py")
norway = load("drive_norway", "norway.py")
bavaria = load("drive_bavaria", "bavaria.py")
newzealand = load("drive_newzealand", "newzealand.py")
canada = load("drive_canada", "canada.py")
usa = load("drive_usa", "usa.py")
slovakia = load("drive_slovakia", "slovakia.py")
svalbard = load("drive_svalbard", "svalbard.py")


@dataclass(frozen=True)
class Source:
    """One country's model: where its files come from and where on Drive they go."""

    key: str
    label: str
    country: str
    path: tuple
    files: object
    largest: int
    total: int
    note: str
    # a folder of its own instead of `<root>/<country>`
    base: str = ""
    # builds each file, `build(name, work, lidar)` → its path, instead of downloading it
    build: object = None
    # files a run builds; a built cell takes long, so few go in one run
    per_run: int = 1
    # `lidar` goes under --root, `aerial` under --aerial-root
    kind: str = "lidar"
    # bytes one run copies of a source streamed straight to Drive; 0 copies through the disk
    stream_bytes: int = 0
    # files streamed at once; a source serving each connection slowly needs many
    streams: int = 4
    # in "All sources" of the completeness check; a source nobody reads leaves it out
    wanted: bool = True


# a new country is an adapter listing `(name, url)` and an entry here
SOURCES = (
    Source(
        "austria",
        "Austria · BEV ALS DTM 1 m",
        "Austria",
        (austria.RELEASE,),
        lambda: austria.files(austria.RELEASE),
        8_200_000_000,
        264_000_000_000,
        "BEV ALS DTM 1 m, CC BY 4.0",
        # the folder that already holds its tiles, not <root>/Austria
        base="1N1nyiZdpzBpgMiIEUiiDwVNyV8le63-H",
    ),
    Source(
        "czechia",
        "Czechia · ČÚZK DMR 5G",
        "Czech",
        ("DMR5G",),
        lambda: czech.files("DMR5G"),
        100_000_000,
        40_000_000_000,
        "ČÚZK DMR 5G, free to use",
    ),
    Source(
        "poland",
        "Poland · GUGiK NMT 1 m LiDAR",
        "Poland",
        ("NMT 1 m LiDAR",),
        poland.files,
        200_000_000,
        1_900_000_000_000,
        "GUGiK NMT 1 m from laser scanning, free to use",
        # the Polish grid downloads these sheets itself, so nothing reads them from Drive
        wanted=False,
    ),
    Source(
        "czechia-grid",
        "Czechia · ČÚZK DMR 5G → 2 m grid",
        "Czech",
        ("DMR5G 2 m grid",),
        lambda: [(n, "") for n in czech.cell_names()],
        2_000_000_000,
        50_000_000_000,
        "ČÚZK DMR 5G triangulated into a 2 m grid, EPSG:3035, free to use",
        build=czech.build_cell,
    ),
    Source(
        "poland-grid",
        "Poland · GUGiK NMT 1 m → grid",
        "Poland",
        ("NMT 1 m grid",),
        lambda: [(n, "") for n in poland.cell_names()],
        6_000_000_000,
        700_000_000_000,
        "GUGiK NMT 1 m from laser scanning, the newest of each sheet, EPSG:3035, free to use",
        build=poland.build_cell,
    ),
    Source(
        "italy-grid",
        "Italy · Trentino and South Tyrol → 1 m grid",
        "Italy",
        ("DTM 1 m grid",),
        lambda: [(n, "") for n in italy.cell_names()],
        6_000_000_000,
        50_000_000_000,
        "LiDAR DTM of the Provincia autonoma di Trento (0.5 m, CC BY 4.0) and of the "
        "Provincia autonoma di Bolzano (2.5 m and 0.5 m, CC0 1.0), EPSG:3035",
        build=italy.build_cell,
    ),
    Source(
        "austria-aerial",
        "Austria · BEV orthophoto 20 cm (aerial)",
        "Austria",
        ("BEV DOP 20 cm",),
        lambda: austria.ortho_files(),
        28_000_000_000,
        490_000_000_000,
        "BEV Digitales Orthophoto (DOP) RGB 20 cm, the newest flight of each block, CC BY 4.0 (© BEV)",
        kind="aerial",
        stream_bytes=80_000_000_000,
    ),
    Source(
        "czechia-aerial",
        "Czechia · ČÚZK orthophoto (aerial)",
        "Czech",
        ("ČÚZK Ortofoto",),
        lambda: czech.ortho_files(),
        300_000_000,
        1_000_000_000_000,
        "ČÚZK Ortofoto ČR, JPEG map sheets in S-JTSK, CC BY 4.0 (© ČÚZK)",
        kind="aerial",
        # a run of ~100 sheets ends in under half an hour, so a failure costs little
        stream_bytes=6_000_000_000,
        # ČÚZK serves a connection at ~0.5 MB/s, but many of them at once
        streams=16,
    ),
    Source(
        "poland-mountains-aerial",
        "Poland mountains · GUGiK orthophoto (aerial)",
        "Poland",
        ("GUGiK Ortofotomapa",),
        lambda: poland.ortho_files(),
        2_000_000_000,
        3_000_000_000_000,
        "GUGiK Ortofotomapa RGB, the newest of each sheet in the Sudetes, Carpathians and Świętokrzyskie "
        "Mountains, GeoTIFF in PL-1992 or PL-2000, free to use (© GUGiK)",
        kind="aerial",
        stream_bytes=6_000_000_000,
        # GUGiK serves one connection at 0.5–0.8 MB/s, but many of them at once
        streams=16,
    ),
    Source(
        "switzerland",
        "Switzerland · swisstopo swissALTI3D 0.5 m",
        "Switzerland",
        ("swissALTI3D 0.5 m",),
        lambda: swiss.files(swiss.ALTI),
        25_000_000,
        800_000_000_000,
        "swisstopo swissALTI3D 0.5 m, the newest year of each 1 km tile, EPSG:2056, free (© swisstopo)",
        # one runner (not "(aerial)" nor a grid); swisstopo's cdn is fast, so a run takes ~2 300 tiles
        stream_bytes=40_000_000_000,
        streams=16,
    ),
    Source(
        "switzerland-aerial",
        "Switzerland · swisstopo SWISSIMAGE → 20 cm grid",
        "Switzerland",
        ("SWISSIMAGE 20 cm",),
        swiss.block_files,
        5_000_000_000,
        450_000_000_000,
        "swisstopo SWISSIMAGE at 20 cm, the newest flight of each 1 km tile, 20 km blocks, EPSG:2056, "
        "free (© swisstopo)",
        build=swiss.build_block,
        kind="aerial",
    ),
    Source(
        "south-tyrol-aerial",
        "Italy · South Tyrol orthophoto 2023 → 20 cm grid",
        "Italy",
        ("South Tyrol orthophoto 2023 20 cm",),
        southtyrol.block_files,
        4_000_000_000,
        80_000_000_000,
        "Orthofoto 2023 of the Provincia autonoma di Bolzano at 20 cm, 20 km blocks, EPSG:25832, "
        "open data (CC0 1.0 on its portal, CC BY 4.0 in its metadata)",
        build=southtyrol.build_block,
        kind="aerial",
    ),
    Source(
        "slovakia-aerial",
        "Slovakia · Ortofotomozaika → 20 cm grid",
        "Slovakia",
        slovakia.folder(),
        slovakia.block_files,
        5_000_000_000,
        450_000_000_000,
        "Ortofotomozaika SR 20 cm, 20 km blocks, EPSG:5514, free with its authors named (GKÚ Bratislava, NLC)",
        build=slovakia.build_block,
        kind="aerial",
    ),
    Source(
        "slovakia-aerial-2023",
        "Slovakia · Ortofotomozaika 2023–2025 → 15 cm grid",
        "Slovakia",
        slovakia.folder("ofmozaika_sk_2023_drive"),
        lambda: slovakia.block_files(source="ofmozaika_sk_2023_drive"),
        9_000_000_000,
        800_000_000_000,
        "Ortofotomozaika SR 15 cm, flights 2023–2025, 20 km blocks, EPSG:5514, CC BY 4.0 (GKÚ Bratislava)",
        build=slovakia.build_block,
        kind="aerial",
    ),
    Source(
        "slovakia-aerial-2017",
        "Slovakia · Ortofotomozaika 2017–2019 → 25 cm grid",
        "Slovakia",
        slovakia.folder("ofmozaika_sk_2017_drive"),
        lambda: slovakia.block_files(source="ofmozaika_sk_2017_drive"),
        3_000_000_000,
        300_000_000_000,
        "Ortofotomozaika SR 25 cm, flights 2017–2019, 20 km blocks, EPSG:5514, free with its authors named "
        "(GKÚ Bratislava, NLC)",
        build=slovakia.build_block,
        kind="aerial",
    ),
    Source(
        "swissalti3d-grid",
        "Switzerland · swisstopo swissALTI3D → 1 m grid",
        "Switzerland",
        ("swissALTI3D 1 m grid",),
        lambda: [(n, "") for n in swiss.cell_names()],
        8_000_000_000,
        120_000_000_000,
        "swisstopo swissALTI3D 0.5 m averaged to 1 m, EPSG:3035 (© swisstopo)",
        build=swiss.build_cell,
    ),
    Source(
        "france-grid",
        "France mountains · IGN LiDAR HD → 1 m grid",
        "France",
        ("LiDAR HD 1 m grid",),
        lambda: [(n, "") for n in france.cell_names()],
        8_000_000_000,
        450_000_000_000,
        "IGN LiDAR HD MNT 0.5 m averaged to 1 m, EPSG:3035, Licence Ouverte 2.0 (© IGN)",
        build=france.build_cell,
    ),
    Source(
        "france-aerial",
        "France mountains · IGN BD ORTHO → 20 cm grid",
        "France",
        ("BD ORTHO 20 cm",),
        france.block_files,
        5_000_000_000,
        900_000_000_000,
        "IGN BD ORTHO RGB 20 cm, 20 km blocks, EPSG:2154, Licence Ouverte 2.0 (© IGN)",
        build=france.build_block,
        kind="aerial",
    ),
    Source(
        "norway-grid",
        "Norway mountains · Kartverket DTM1 → 1 m grid",
        "Norway",
        ("DTM1 1 m grid",),
        lambda: [(n, "") for n in norway.cell_names()],
        9_000_000_000,
        650_000_000_000,
        "Kartverket DTM1 (NHM) 1 m, EPSG:3035, CC BY 4.0 (© Kartverket)",
        build=norway.build_cell,
    ),
    Source(
        "svalbard",
        "Norway, Svalbard · NPI terrain models 2–5 m",
        "Norway",
        ("Svalbard DTM 2-5 m",),
        svalbard.files,
        1_500_000_000,
        12_000_000_000,
        "Norwegian Polar Institute's regional terrain models of Svalbard, 2–5 m, ZIPs as published, "
        "EPSG:25833 and 25835, CC BY 4.0 (© Norsk Polarinstitutt)",
    ),
    Source(
        "bavaria-grid",
        "Germany, Bavarian Alps · LDBV DGM1 → 1 m grid",
        "Germany",
        ("DGM1 1 m grid",),
        lambda: [(n, "") for n in bavaria.cell_names()],
        6_000_000_000,
        40_000_000_000,
        "LDBV DGM1 1 m of Bavaria, EPSG:3035, CC BY 4.0 (© Bayerische Vermessungsverwaltung)",
        build=bavaria.build_cell,
    ),
    Source(
        "bavaria-aerial",
        "Germany, Bavarian Alps · LDBV DOP20 → 20 cm grid",
        "Germany",
        ("DOP20 20 cm",),
        bavaria.dop_block_files,
        3_000_000_000,
        120_000_000_000,
        "LDBV DOP20 RGB 20 cm of Bavaria, 10 km blocks, EPSG:25832, CC BY 4.0 (© Bayerische Vermessungsverwaltung)",
        build=bavaria.build_dop_block,
        kind="aerial",
    ),
    Source(
        "new-zealand",
        "New Zealand mountains · LINZ LiDAR 1 m DEM",
        "New Zealand",
        ("LiDAR 1 m DEM",),
        newzealand.files,
        1_700_000_000,
        75_000_000_000,
        "LINZ New Zealand LiDAR 1 m DEM, Topo50 sheets in NZTM, CC BY 4.0 (© Toitū Te Whenua LINZ)",
        # the bucket answers Range, so sheets stream past the runner's disk
        stream_bytes=40_000_000_000,
        streams=8,
    ),
    Source(
        "canada-grid",
        "Canada · NRCan HRDEM → 1 m grid",
        "Canada",
        ("HRDEM 1 m grid",),
        lambda: [(n, "") for n in canada.cell_names()],
        6_000_000_000,
        300_000_000_000,
        "NRCan HRDEM mosaic 1 m (LiDAR DTM), 50 km cells in EPSG:3979, Open Government Licence – Canada",
        build=canada.build_cell,
    ),
    Source(
        "usa-grid",
        "USA · USGS 3DEP 1 m → grid",
        "USA",
        ("3DEP 1 m grid",),
        lambda: [(n, "") for n in usa.cell_names()],
        6_000_000_000,
        1_000_000_000_000,
        "USGS 3DEP 1 m DEM, every project's tiles, the newest on top, 50 km cells in EPSG:6350, public domain",
        build=usa.build_cell,
    ),
)
