#!/usr/bin/env python3
"""GUGiK's 1 m terrain sheets of Poland measured by laser scanning, as `(name, url)` for `raw.py`."""

import http.client
import importlib.util
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor

INDEX = "https://mapy.geoportal.gov.pl/wss/service/PZGIK/NumerycznyModelTerenuEVRF2007/WFS/Skorowidze"
# half the sheets come from aerial photos at 0.5 m error; laser scanning gives 0.1–0.2 m
FILTER = (
    '<fes:Filter xmlns:fes="http://www.opengis.net/fes/2.0"><fes:And>'
    "<fes:PropertyIsEqualTo><fes:ValueReference>zrodlo_danych</fes:ValueReference>"
    "<fes:Literal>Skaning laserowy</fes:Literal></fes:PropertyIsEqualTo>"
    "<fes:PropertyIsEqualTo><fes:ValueReference>char_przestrz</fes:ValueReference>"
    "<fes:Literal>1.00 m</fes:Literal></fes:PropertyIsEqualTo>"
    "</fes:And></fes:Filter>"
)
PAGE = 5000
# a shorter list is a broken index, not a smaller country (56 020 sheets in December 2026)
MIN_SHEETS = 40_000
TRIES = 6


def read(url, opener=urllib.request.urlopen, sleep=time.sleep):
    """A GUGiK answer's text; the index is slow and drops now and then, so it is retried."""
    for attempt in range(1, TRIES + 1):
        try:
            with opener(urllib.request.Request(url), timeout=300) as resp:
                return resp.read().decode("utf-8")
        except (OSError, http.client.HTTPException) as exc:
            print(f"  index read {attempt} broke off: {exc}", flush=True)
            sleep(min(2**attempt, 60))
    raise SystemExit(f"::error::GUGiK's sheet index could not be read in {TRIES} attempts: {url}")


def layers(capabilities):
    """The yearly index layers the service offers, oldest first, so a new year comes in by itself."""
    return sorted(set(re.findall(r"gugik:SkorowidzNMT\d{4}", capabilities)))


def page_url(layer, start, where=FILTER):
    query = {
        "SERVICE": "WFS",
        "VERSION": "2.0.0",
        "REQUEST": "GetFeature",
        "TYPENAMES": layer,
        "PROPERTYNAME": "godlo,akt_data,url_do_pobrania,uklad_xy",
        "COUNT": str(PAGE),
        "STARTINDEX": str(start),
        "FILTER": where,
    }
    return f"{INDEX}?{urllib.parse.urlencode(query)}"


def sheets_in(page):
    """`[{sheet, system, date, url}]` of one index page."""
    out = []
    for member in page.split("<wfs:member>")[1:]:

        def field(name, text=member):
            hit = re.search(rf"<gugik:{name}>([^<]+)", text)
            return hit[1].strip() if hit else ""

        date = re.search(r"<gml:timePosition>([^<]+)", member)
        url = field("url_do_pobrania")
        if url:
            out.append(
                {"sheet": field("godlo"), "system": field("uklad_xy"), "date": date[1] if date else "", "url": url}
            )
    return out


def layer_sheets(layer, fetch=read):
    """Every LiDAR 1 m sheet of one yearly layer, page by page."""
    out, start = [], 0
    while True:
        page = sheets_in(fetch(page_url(layer, start)))
        out += page
        if len(page) < PAGE:
            return out
        start += PAGE


def newest(rows):
    """The newest version of each sheet; a sheet is its name in its coordinate system."""
    best = {}
    for row in rows:
        key = (row["system"], row["sheet"])
        if key not in best or (row["date"], row["url"]) > (best[key]["date"], best[key]["url"]):
            best[key] = row
    return list(best.values())


def files(fetch=read):
    """The newest LiDAR 1 m version of every sheet, named as GUGiK names the file, sorted."""
    names = layers(fetch(f"{INDEX}?SERVICE=WFS&REQUEST=GetCapabilities"))
    with ThreadPoolExecutor(len(names) or 1) as pool:
        rows = [r for part in pool.map(lambda n: layer_sheets(n, fetch), names) for r in part]
    chosen = newest(rows)
    if len(chosen) < MIN_SHEETS:
        raise SystemExit(f"::error::GUGiK's index gave {len(chosen)} LiDAR sheets, expecting over {MIN_SHEETS}.")
    return sorted((os.path.basename(urllib.parse.urlsplit(r["url"]).path), r["url"]) for r in chosen)


def _load(name, path):
    """workers/*.py can't be imported normally because of the dash in some names."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, os.path.join(os.path.dirname(os.path.abspath(__file__)), path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


grid50 = _load("drive_grid50", "grid50.py")

# the 50 km EPSG:3035 cells holding LiDAR 1 m sheets (each asked of the index, December 2026)
CELL_ROWS = {
    2900000: [(5000000, 5050000)],
    2950000: [(4900000, 5250000)],
    3000000: [(4750000, 5250000)],
    3050000: [(4650000, 5250000)],
    3100000: [(4650000, 5300000)],
    3150000: [(4600000, 5300000)],
    3200000: [(4600000, 5250000)],
    3250000: [(4600000, 5250000)],
    3300000: [(4550000, 5250000)],
    3350000: [(4600000, 5250000)],
    3400000: [(4550000, 5250000)],
    3450000: [(4600000, 5200000)],
    3500000: [(4700000, 5200000)],
    3550000: [(4800000, 4850000)],
}
GRID_PREFIX = "PL_NMT"
GRID_M = 1
INDEX_EPSG = 2180
# a sheet's own coordinate system; ASCII grids carry none
SYSTEMS = {"PL-1992": 2180, "PL-2000:S5": 2176, "PL-2000:S6": 2177, "PL-2000:S7": 2178, "PL-2000:S8": 2179}
# GUGiK serves one connection at 0.5–0.8 MB/s, so the speed is in how many run at once
JOBS = 24
TIFF = ["-co", "COMPRESS=DEFLATE", "-co", "PREDICTOR=3", "-co", "TILED=YES"]


def cell_names():
    return [grid50.cell_name(GRID_PREFIX, n, e) for n, e in grid50.expand(CELL_ROWS)]


def cell_filter(box):
    """The LiDAR 1 m filter narrowed to sheets touching an EPSG:2180 box (northing first, as 2180 is)."""
    x0, y0, x1, y1 = box
    where = (
        "<fes:BBOX><fes:ValueReference>msGeometry</fes:ValueReference>"
        '<gml:Envelope xmlns:gml="http://www.opengis.net/gml/3.2" srsName="urn:ogc:def:crs:EPSG::2180">'
        f"<gml:lowerCorner>{y0} {x0}</gml:lowerCorner><gml:upperCorner>{y1} {x1}</gml:upperCorner>"
        "</gml:Envelope></fes:BBOX>"
    )
    return FILTER.replace("</fes:And>", where + "</fes:And>")


def cell_sheets(box, fetch=read):
    """The newest LiDAR 1 m version of every sheet touching the box, across the yearly layers."""
    names = layers(fetch(f"{INDEX}?SERVICE=WFS&REQUEST=GetCapabilities"))
    rows = []
    for layer in names:
        start = 0
        while True:
            page = sheets_in(fetch(page_url(layer, start, cell_filter(box))))
            rows += page
            if len(page) < PAGE:
                break
            start += PAGE
    return newest(rows)


def epsg_of(system):
    if system not in SYSTEMS:
        raise SystemExit(f'::error::Sheet coordinate system "{system}" is unknown; known: {", ".join(SYSTEMS)}.')
    return SYSTEMS[system]


def inner(path):
    """What GDAL opens: the file, or the grid inside a zip."""
    if not path.lower().endswith(".zip"):
        return path
    with zipfile.ZipFile(path) as z:
        member = next(m for m in z.namelist() if m.lower().endswith((".asc", ".xyz", ".txt")))
    return f"/vsizip/{path}/{member}"


def _lines(path):
    if not path.lower().endswith(".zip"):
        with open(path, encoding="ascii") as f:
            yield from f
        return
    with zipfile.ZipFile(path) as z:
        member = next(m for m in z.namelist() if m.lower().endswith((".xyz", ".txt")))
        with z.open(member) as f:
            for line in f:
                yield line.decode("ascii")


def xyz_grid(path, dest, step=GRID_M, nodata="-9999"):
    """A sheet's XYZ points, in any order and with holes, as an ASCII grid; holes become nodata."""
    points = []
    for number, line in enumerate(_lines(path), 1):
        parts = line.split()
        if not parts:
            continue
        try:
            x, y, z = float(parts[0]), float(parts[1]), parts[2]
            float(z)
        except (ValueError, IndexError):
            raise SystemExit(f"::error::{os.path.basename(path)} line {number} is no X Y Z point: {line.strip()!r}")
        points.append((x, y, z))
    if not points:
        raise SystemExit(f"::error::{os.path.basename(path)} holds no points.")
    x0 = min(p[0] for p in points)
    y1 = max(p[1] for p in points)
    cells = {}
    for x, y, z in points:
        col, row = (x - x0) / step, (y1 - y) / step
        if abs(col - round(col)) > 1e-6 or abs(row - round(row)) > 1e-6:
            raise SystemExit(f"::error::{os.path.basename(path)} has point {x} {y} off its {step} m grid.")
        cells[round(row), round(col)] = z
    cols = max(c for _, c in cells) + 1
    rows = max(r for r, _ in cells) + 1
    with open(dest, "w", encoding="ascii") as out:
        # the points are cell centres, the grid's corner lies half a cell out
        out.write(f"ncols {cols}\nnrows {rows}\n")
        out.write(f"xllcorner {x0 - step / 2}\nyllcorner {y1 - (rows - 0.5) * step}\n")
        out.write(f"cellsize {step}\nNODATA_value {nodata}\n")
        for r in range(rows):
            out.write(" ".join(cells.get((r, c), nodata) for c in range(cols)) + "\n")
    return dest


def build_cell(name, work, net):
    """One 50 km cell: its newest LiDAR sheets downloaded and warped into a 1 m COG, newer on top."""
    _prefix, n, e = grid50.parse(name)
    sheets = cell_sheets(grid50.envelope(n, e, INDEX_EPSG))
    if not sheets:
        raise SystemExit(f"::error::Cell {name} has no LiDAR sheet, though the cell list says it does.")
    net.log(f"{name}: {len(sheets)} LiDAR sheets")
    src = os.path.join(work, "sheets")
    os.makedirs(src, exist_ok=True)

    def get(row):
        path = os.path.join(src, os.path.basename(urllib.parse.urlsplit(row["url"]).path))
        net.fetch(row["url"], path, net.remote_size(row["url"]))
        tif = path + ".tif"
        grid = inner(path)
        # a text sheet is a GeoTIFF at once: a fifth of the disk, and the warp reads it 5× faster
        translate = ["gdal_translate", "-q", "-a_srs", f"EPSG:{epsg_of(row['system'])}", *TIFF]
        try:
            net.run([*translate, grid, tif])
        except RuntimeError:
            # GDAL's XYZ driver wants a whole rectangle in row order; partial sheets give neither
            if not grid.lower().endswith((".xyz", ".txt")):
                raise
            net.run([*translate, xyz_grid(path, path + ".asc"), tif])
        for done in (path, path + ".asc"):
            if os.path.exists(done):
                os.remove(done)
        return tif

    # gdalwarp paints later inputs over earlier ones, so the newest sheet wins an overlap
    ordered = sorted(sheets, key=lambda r: (r["date"], r["url"]))
    with ThreadPoolExecutor(JOBS) as pool:
        tifs = list(pool.map(get, ordered))
    dest = os.path.join(work, name)
    net.warp_cell(tifs, dest, n, e, GRID_M, None)
    for f in os.listdir(src):
        os.remove(os.path.join(src, f))
    return dest


ORTHO_INDEX = "https://mapy.geoportal.gov.pl/wss/service/PZGIK/ORTO/WFS/Skorowidze"
# EPSG:2180 boxes (east, north) of the Sudetes, the Carpathians and the Świętokrzyskie Mountains
MOUNTAINS = {
    "sudetes-west": (215000, 261000, 360000, 356000),
    "sudetes-east": (329000, 255000, 401000, 290000),
    "carpathians": (478000, 126000, 792000, 239000),
    "swietokrzyskie": (605000, 321000, 669000, 351000),
}
# a shorter list is a broken index: the mountains hold ~35 000 km² of 5 km² sheets
MIN_ORTHO_SHEETS = 3_000


def ortho_layers(capabilities):
    """The yearly orthophoto index layers, oldest first, whatever GUGiK spells between Orto and the year."""
    found = set(re.findall(r"gugik:SkorowidzOrto[A-Za-z_]*\d{4}", capabilities))
    return sorted(found, key=lambda name: (name[-4:], name))


def ortho_page_url(layer, start, box):
    """One page of a layer's sheets touching an EPSG:2180 box (northing first, as 2180 is)."""
    x0, y0, x1, y1 = box
    where = (
        '<fes:Filter xmlns:fes="http://www.opengis.net/fes/2.0">'
        "<fes:BBOX><fes:ValueReference>msGeometry</fes:ValueReference>"
        '<gml:Envelope xmlns:gml="http://www.opengis.net/gml/3.2" srsName="urn:ogc:def:crs:EPSG::2180">'
        f"<gml:lowerCorner>{y0} {x0}</gml:lowerCorner><gml:upperCorner>{y1} {x1}</gml:upperCorner>"
        "</gml:Envelope></fes:BBOX></fes:Filter>"
    )
    query = {
        "SERVICE": "WFS",
        "VERSION": "2.0.0",
        "REQUEST": "GetFeature",
        "TYPENAMES": layer,
        "PROPERTYNAME": "godlo,akt_data,url_do_pobrania,uklad_xy,kolor,piksel",
        "COUNT": str(PAGE),
        "STARTINDEX": str(start),
        "FILTER": where,
    }
    return f"{ORTHO_INDEX}?{urllib.parse.urlencode(query)}"


def pixel_of(text):
    """A sheet's pixel in metres; an unreadable one sorts as the coarsest."""
    try:
        return float(text.replace(",", ".").split()[0])
    except (ValueError, IndexError):
        return float("inf")


def ortho_sheets_in(page):
    """`[{sheet, system, date, url, pixel}]` of one index page's colour sheets; CIR and grey are left out."""
    out = []
    for member in page.split("<wfs:member>")[1:]:
        row = sheets_in("<wfs:member>" + member)
        colour = re.search(r"<gugik:kolor>([^<]+)", member)
        if not row or not colour or colour[1].strip().upper() != "RGB":
            continue
        pixel = re.search(r"<gugik:piksel>([^<]+)", member)
        out.append({**row[0], "pixel": pixel_of(pixel[1]) if pixel else float("inf")})
    return out


def newest_ortho(rows):
    """The newest photo of each sheet; of two flown the same day, the finer."""
    best = {}
    for row in rows:
        key = (row["system"], row["sheet"])
        rank = (row["date"], -row["pixel"], row["url"])
        if key not in best or rank > (best[key]["date"], -best[key]["pixel"], best[key]["url"]):
            best[key] = row
    return list(best.values())


def ortho_files(fetch=read, boxes=MOUNTAINS):
    """The newest colour orthophoto of every sheet in the mountains, named as GUGiK names the file, sorted."""
    names = ortho_layers(fetch(f"{ORTHO_INDEX}?SERVICE=WFS&REQUEST=GetCapabilities"))
    if not names:
        raise SystemExit(f"::error::GUGiK's orthophoto index lists no yearly layer: {ORTHO_INDEX}")

    def layer_box(job):
        layer, box = job
        out, start = [], 0
        while True:
            text = fetch(ortho_page_url(layer, start, box))
            out += ortho_sheets_in(text)
            if text.count("<wfs:member>") < PAGE:
                return out
            start += PAGE

    jobs = [(layer, box) for layer in names for box in boxes.values()]
    with ThreadPoolExecutor(8) as pool:
        rows = [r for part in pool.map(layer_box, jobs) for r in part]
    chosen = newest_ortho(rows)
    if len(chosen) < MIN_ORTHO_SHEETS:
        raise SystemExit(
            f"::error::GUGiK's index gave {len(chosen)} mountain sheets, expecting over {MIN_ORTHO_SHEETS}."
        )
    out = sorted((os.path.basename(urllib.parse.urlsplit(r["url"]).path), r["url"]) for r in chosen)
    twins = sorted({a for (a, _), (b, _) in zip(out, out[1:]) if a == b})
    if twins:
        # Drive keeps files by name, so two sheets of one name would overwrite each other
        raise SystemExit(f"::error::GUGiK names several sheets alike: {', '.join(twins[:5])}")
    return out
