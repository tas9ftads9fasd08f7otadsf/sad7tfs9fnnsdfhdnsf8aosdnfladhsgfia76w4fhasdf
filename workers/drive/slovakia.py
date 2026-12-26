#!/usr/bin/env python3
"""Slovakia's Ortofotomozaika cycles, built into 20 km blocks from sheets inside the state's ZIPs for `raw.py`."""

import importlib.util
import json
import math
import os
import re
import sys
import zlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

_HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, path):
    """workers/*.py can't be imported normally because of the dash in some names."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, os.path.join(_HERE, path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


zips = _load("drive_zip_remote", "zip-remote.py")

SETTINGS = os.path.join(os.path.dirname(os.path.dirname(_HERE)), "config", "map-settings.json")
SOURCE = "ofmozaika_sk_drive"
# each cycle's entry of `sources.aerial` and the prefix of its blocks, which tells them apart
CYCLES = {
    "ofmozaika_sk_2017_drive": "SK_ORTHO2017_25cm",
    SOURCE: "SK_ORTHO_20cm",
    "ofmozaika_sk_2023_drive": "SK_ORTHO2023_15cm",
}
SRC_EPSG = 5514
# a sheet's cell; at the border the sheet itself is cut shorter
CELL = (2500, 2000)
BLOCK_KM = 20
PREFIX = CYCLES[SOURCE]
_BLOCK = re.compile(r"^(SK_ORTHO\w*?)_W(\d+)_S(\d+)\.tif$")
# `ZILINA_7-5` is the 8th cell west and the 6th south of ZILINA's north-east corner
_SHEET = re.compile(r"^(.+)_(\d+)-(\d+)\.tif$")
JOBS = 8
TRIES = 3


@dataclass(frozen=True)
class Sheet:
    """One sheet: its cell's south-west corner in metres, and its members in the ZIP."""

    name: str
    cell: tuple
    order: int
    tif: dict
    tfw: dict


def settings(path=SETTINGS, source=SOURCE):
    """A cycle's entry of `sources.aerial`, whose `zips` and `drive` folder belong together."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)["sources"]["aerial"][source]


def folder(source=SOURCE):
    """The Drive folder below the country's; other ZIPs need another, or old blocks would stay."""
    return tuple(settings(source=source)["drive"][1:])


def corner(tfw):
    """A sheet's west and north edge from its world file, which gives the first pixel's centre."""
    # the 2017–2019 cycle writes some with decimal commas
    a, _d, _b, e, x, y = (float(v.replace(",", ".")) for v in tfw.split())
    return round(x - a / 2, 2), round(y - e / 2, 2)


def cell_at(west, north):
    """The cell a sheet lies in; a border sheet starts inside its cell."""
    w, h = CELL
    return math.floor(west / w) * w, math.ceil(north / h) * h - h


def pairs(archive):
    """`{sheet file: (tif, tfw)}` of an archive; a photo without its world file is an error."""
    members = {os.path.basename(e["name"]): e for e in archive.entries()}
    out = {}
    for name, tif in members.items():
        if not name.endswith(".tif"):
            continue
        tfw = members.get(name[: -len("tif")] + "tfw")
        if tfw is None or not _SHEET.match(name):
            raise SystemExit(f"::error::{archive.url}: sheet {name} has no world file or an unknown name.")
        out[name] = (tif, tfw)
    if not out:
        raise SystemExit(f"::error::{archive.url} holds no sheet.")
    return out


def origins(archive, found):
    """`{sheet file: cell}`, reading one world file a town, since the rest follow from their names."""
    towns, read = {}, {}
    for name in sorted(found):
        town, i, j = _SHEET.match(name).groups()
        # an 11th cell lies past either edge of its map, which its name doesn't tell
        if int(i) > 9 or int(j) > 9:
            read[name] = name
        else:
            towns.setdefault(town, name)
    asked = sorted({*towns.values(), *read})
    with ThreadPoolExecutor(JOBS) as pool:
        texts = pool.map(lambda n: archive.head(found[n][1]).decode("ascii"), asked)
        cells = {n: cell_at(*corner(t)) for n, t in zip(asked, texts)}
    out = {}
    for name in found:
        if name in read:
            out[name] = cells[name]
            continue
        town, i, j = _SHEET.match(name).groups()
        first = towns[town]
        _town, i0, j0 = _SHEET.match(first).groups()
        x, y = cells[first]
        out[name] = (x - (int(i) - int(i0)) * CELL[0], y - (int(j) - int(j0)) * CELL[1])
    return out


def sheets(urls=None, remote=zips.RemoteZip, source=SOURCE):
    """`(archives, every sheet of them)`; only the ZIPs' directories and some world files are read."""
    archives = [remote(u, verbose=False) for u in (settings(source=source)["zips"] if urls is None else urls)]
    out = []
    for order, archive in enumerate(archives):
        found = pairs(archive)
        cells = origins(archive, found)
        out += [Sheet(n, cells[n], order, *found[n]) for n in sorted(found)]
    return archives, out


def block_of(cell, prefix=PREFIX):
    step = BLOCK_KM * 1000
    return f"{prefix}_W{-(cell[0] // step) * BLOCK_KM}_S{-(cell[1] // step) * BLOCK_KM}.tif"


def block_box(name):
    """A block's `(west, south, east, north)` in EPSG:5514 metres, which are negative in Slovakia."""
    m = _BLOCK.match(name)
    if not m or m[1] not in CYCLES.values():
        raise SystemExit(f"::error::{name} is no Slovak orthophoto block.")
    w, s = (-int(v) * 1000 for v in m.groups()[1:])
    return (w, s, w + BLOCK_KM * 1000, s + BLOCK_KM * 1000)


def source_of(name):
    """The cycle a block belongs to, by its prefix."""
    block_box(name)
    prefix = _BLOCK.match(name)[1]
    return next(k for k, v in CYCLES.items() if v == prefix)


def block_files(listing=None, source=SOURCE):
    """Every block of a cycle with a sheet, as `(name, "")` sorted, for `raw.py` to build."""
    _archives, found = sheets(source=source) if listing is None else listing
    return [(b, "") for b in sorted({block_of(s.cell, CYCLES[source]) for s in found})]


def unpack(archive, sheet, into):
    """The sheet's photo and world file in `into`; the photo is checked by the ZIP's CRC."""
    path = os.path.join(into, f"{sheet.order}-{sheet.name}")
    for attempt in range(1, TRIES + 1):
        crc = 0

        def write(_entry, stream):
            nonlocal crc
            with open(path, "wb") as f:
                while chunk := stream.read(1 << 20):
                    crc = zlib.crc32(chunk, crc)
                    f.write(chunk)

        try:
            archive.extract_span([dict(sheet.tif)], write)
        except (zips.RemoteZipError, zlib.error) as exc:
            print(f"  {sheet.name}: attempt {attempt} broke off: {exc}", flush=True)
            continue
        if crc == sheet.tif["crc"]:
            with open(path[: -len("tif")] + "tfw", "wb") as f:
                f.write(archive.head(sheet.tfw).replace(b",", b"."))
            return path
        print(f"  {sheet.name}: attempt {attempt} came broken", flush=True)
    raise SystemExit(f"::error::Sheet {sheet.name} came broken {TRIES} times from {archive.url}.")


def build_block(name, work, net, listing=None):
    """One block at its cycle's resolution in S-JTSK, masked where no sheet lies, as a JPEG COG."""
    source = source_of(name)
    archives, found = sheets(source=source) if listing is None else listing
    # a later ZIP of the settings paints over an earlier one
    todo = sorted((s for s in found if block_of(s.cell, CYCLES[source]) == name), key=lambda s: (s.order, s.name))
    if not todo:
        raise SystemExit(f"::error::Block {name} has no sheet, though the block list says it does.")
    net.log(f"{name}: {len(todo)} sheets, {sum(s.tif['csize'] for s in todo) / 1e9:.1f} GB")
    sub = os.path.join(work, name[: -len(".tif")])
    os.makedirs(sub, exist_ok=True)
    with ThreadPoolExecutor(JOBS) as pool:
        parts = list(pool.map(lambda s: unpack(archives[s.order], s, sub), todo))
    inputs, vrt, dest = (os.path.join(work, name + ext) for ext in (".txt", ".vrt", ""))
    with open(inputs, "w", encoding="utf-8") as f:
        f.write("".join(p + "\n" for p in parts))
    net.run(["gdalbuildvrt", "-q", "-addalpha", "-a_srs", f"EPSG:{SRC_EPSG}", "-input_file_list", inputs, vrt])
    net.run(
        [
            "gdal_translate", "-q", "-of", "COG", "-co", "COMPRESS=JPEG", "-co", "QUALITY=85",
            "-co", "BIGTIFF=YES", "-co", "NUM_THREADS=ALL_CPUS", vrt, dest,
        ]
    )  # fmt: skip
    for path in [inputs, vrt, *parts, *(p[: -len("tif")] + "tfw" for p in parts)]:
        os.remove(path)
    os.rmdir(sub)
    return dest
