#!/usr/bin/env python3
"""A photo source's GeoTIFF mosaics on Drive → XYZ JPEG tiles in `aerial.py`'s cache, as if fetched.

    AERIAL_DRIVE_ROOT=<id> python3 workers/mountain/aerial.py --season=summer --source=bev_dop \
        --bbox=11.18,47.25,11.78,47.52 --poly=data/region.geojson --out=karwendel_west-aerial_summer.pmtiles
"""

import importlib.util
import io
import json
import os
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing

_HERE = os.path.dirname(os.path.abspath(__file__))
_DRIVE = os.path.join(os.path.dirname(_HERE), "drive")
R = 20037508.342789244
SIZE = 256
ROOT_ENV = "AERIAL_DRIVE_ROOT"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def log(msg):
    print(msg, flush=True)


def tile_path(cache, z, x, y):
    """Where `aerial.py`'s fetcher keeps a tile."""
    return os.path.join(cache, str(z), str(x), f"{y}.jpg")


def resolution(z):
    return 2 * R / (SIZE * 2**z)


def grid(x0, y0, x1, y1, z):
    """Web-mercator bounds of tiles x0…x1-1, y0…y1-1 at zoom z, as gdalwarp's `-te`."""
    t = SIZE * resolution(z)
    return (x0 * t - R, R - y1 * t, x1 * t - R, R - y0 * t)


def ring_box(ring):
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    return min(xs), min(ys), max(xs), max(ys)


def overlaps(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def inside(point, ring):
    """Whether the point lies in the ring (even-odd)."""
    x, y = point
    hit = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


def pick(extents, bbox):
    """The mosaics whose WGS 84 outline reaches into the box, by name."""
    return sorted(name for name, ring in extents.items() if overlaps(ring_box(ring), bbox))


def uncovered(extents, points):
    """The points no mosaic covers: where Drive lacks a block, the photos would be black."""
    return [p for p in points if not any(inside(p, ring) for ring in extents.values())]


def missing(cache, wanted):
    """The wanted tiles the cache lacks."""
    return [t for t in wanted if not os.path.isfile(tile_path(cache, *t))]


def unpack(mbtiles, cache):
    """Every tile of GDAL's MBTiles into the cache, its TMS row turned to an XYZ one."""
    count = 0
    with closing(sqlite3.connect(mbtiles)) as db:
        for z, x, row, data in db.execute("SELECT zoom_level, tile_column, tile_row, tile_data FROM tiles"):
            path = tile_path(cache, z, x, (1 << z) - 1 - row)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)
            count += 1
    return count


def pyramid(cache, maxzoom, minzoom, wanted, quality=85):
    """Each wanted tile below `maxzoom` from its four children, deepest first; none of them, none."""
    if not wanted:
        return 0
    from PIL import Image  # noqa: PLC0415

    made = 0
    for z in range(maxzoom - 1, minzoom - 1, -1):
        for x, y in sorted((x, y) for tz, x, y in wanted if tz == z):
            canvas, found = Image.new("RGB", (2 * SIZE, 2 * SIZE)), False
            for dx in (0, 1):
                for dy in (0, 1):
                    child = tile_path(cache, z + 1, 2 * x + dx, 2 * y + dy)
                    if os.path.isfile(child) and os.path.getsize(child) > 0:
                        with Image.open(child) as img:
                            canvas.paste(img.convert("RGB").resize((SIZE, SIZE)), (dx * SIZE, dy * SIZE))
                        found = True
            if found:
                out = tile_path(cache, z, x, y)
                os.makedirs(os.path.dirname(out), exist_ok=True)
                buf = io.BytesIO()
                canvas.resize((SIZE, SIZE), Image.Resampling.BOX).save(buf, "JPEG", quality=quality)
                with open(out, "wb") as f:
                    f.write(buf.getvalue())
                made += 1
    return made


def run(cmd, env):
    log("  $ " + " ".join(cmd))
    return subprocess.run(cmd, env=env, check=True, capture_output=True, text=True)


def folder_of(creds, folder, root, parts):
    """The source's folder below the aerial root, by its path."""
    fid = folder.folder_id(root)
    for part in parts:
        found = folder.find_folder(creds, fid, part)
        if found is None:
            raise SystemExit(
                f'::error::Drive folder {fid} has no subfolder "{part}". Fill it with '
                f"Data · LiDAR and aerial import to Drive."
            )
        fid = found
    return fid


def extents_of(base, names, env):
    """Each mosaic's WGS 84 outline as gdalinfo reads it from its header."""
    out = {}
    for name in names:
        info = json.loads(run(["gdalinfo", "-json", "-nomd", f"/vsicurl/{base}/{name}"], env).stdout)
        out[name] = [tuple(p) for p in info["wgs84Extent"]["coordinates"][0][:-1]]
    return out


def render(conf, bbox, minzoom, maxzoom, cache, wanted, rings, tile_range, env=None):
    """Fill the cache with every wanted tile from the source's mosaics on Drive."""
    deep = [t for t in wanted if t[0] == maxzoom]
    if not missing(cache, deep):
        log(f"All {len(deep)} z{maxzoom} tiles are in the cache – Drive isn't read.")
    else:
        warp(conf, bbox, maxzoom, cache, rings, tile_range, env)
    made = pyramid(cache, maxzoom, minzoom, [t for t in wanted if t[0] < maxzoom and missing(cache, [t])])
    log(f"z{minzoom}–z{maxzoom - 1}: {made} tiles from their children")


def scratch(cache):
    """A temporary folder beside the cache, whose parent a fresh runner has yet to make."""
    parent = os.path.dirname(os.path.abspath(cache))
    os.makedirs(parent, exist_ok=True)
    return tempfile.TemporaryDirectory(dir=parent)


def conversion(conf):
    """gdalwarp's own way from the mosaics to web mercator, for a source whose datum PROJ guesses badly."""
    steps = conf.get("pipeline")
    return ["-ct", " ".join(steps)] if steps else []


def warp(conf, bbox, maxzoom, cache, rings, tile_range, env=None):
    """The box at `maxzoom` warped from the mosaics on Drive, through the shim, into the cache."""
    serve = _load("drive_serve", os.path.join(_DRIVE, "serve.py"))
    auth = _load("drive_auth", os.path.join(_DRIVE, "auth.py"))
    folder = _load("drive_folder", os.path.join(_DRIVE, "folder.py"))
    root = os.environ.get(ROOT_ENV, "").strip()
    if not root:
        raise SystemExit(f"::error::Photos on Drive need {ROOT_ENV}, the Drive folder of aerial photos.")
    try:
        creds = auth.from_env()
    except auth.AuthError as exc:
        raise SystemExit(f"::error::{exc}")
    if creds is None:
        raise SystemExit("::error::Photos on Drive are read signed in only; add the Drive secrets.")
    fid = folder_of(creds, folder, root, conf["drive"])
    files, _skipped = folder.listing(creds, fid)
    ids = {f["name"]: f["id"] for f in files if f["path"] == f["name"] and f["name"].endswith(".tif")}
    if not ids:
        raise SystemExit(f"::error::Drive folder {fid} ({'/'.join(conf['drive'])}) holds no GeoTIFF.")
    log(f"{len(ids)} mosaics in {'/'.join(conf['drive'])}")
    base, _sizes, stats = serve.serve(ids, 0, creds=creds)
    # the shift grid a pipeline names is downloaded by PROJ; other sources stay as PROJ has them
    env = serve.gdal_env({**(env or {}), **({"PROJ_NETWORK": "ON"} if conf.get("pipeline") else {})})
    extents = extents_of(base, sorted(ids), env)
    names = pick(extents, bbox)
    points = [p for ring, hole in (rings or []) if not hole for p in ring] or [
        (bbox[0], bbox[1]), (bbox[2], bbox[1]), (bbox[2], bbox[3]), (bbox[0], bbox[3])
    ]  # fmt: skip
    gaps = uncovered({n: extents[n] for n in names}, points)
    if gaps:
        raise SystemExit(
            f"::error::No mosaic on Drive covers {len(gaps)} points of the outline, e.g. {gaps[:3]} – "
            f"a block is missing; copy it with Data · LiDAR and aerial import to Drive."
        )
    log(f"Mosaics over the box: {', '.join(names)}")
    x0, y0, x1, y1 = tile_range(bbox, maxzoom)
    res = resolution(maxzoom)
    t0 = time.time()
    with scratch(cache) as tmp:
        out = os.path.join(tmp, "warp.mbtiles")
        run(
            [
                "gdalwarp", "-q", "-multi", "-wo", "NUM_THREADS=ALL_CPUS", "-t_srs", "EPSG:3857", *conversion(conf),
                "-te", *map(repr, grid(x0, y0, x1, y1, maxzoom)), "-tr", repr(res), repr(res),
                "-r", "bilinear", "-of", "MBTiles", "-co", "TILE_FORMAT=JPEG", "-co", "QUALITY=85",
                *(f"/vsicurl/{base}/{n}" for n in names), out,
            ],
            env,
        )  # fmt: skip
        count = unpack(out, cache)
    with stats["lock"]:
        got = stats["bytes"]
    log(f"z{maxzoom}: {count} tiles warped in {time.time() - t0:.0f} s, {got / 2**30:.2f} GiB read from Drive")
