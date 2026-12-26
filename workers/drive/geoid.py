#!/usr/bin/env python3
"""The EGM2008 grid that turns ellipsoidal heights into heights above the sea.

Without the grid gdalwarp keeps the ellipsoidal heights and says nothing, so it
is fetched, checked and tried on a tiny raster before anything is read.
A module: `geoid = load("drive_geoid", "geoid.py")`.
"""

import hashlib
import os
import subprocess
import urllib.request

NAME = "us_nga_egm08_25.tif"
URL = f"https://cdn.proj.org/{NAME}"
SHA256 = "4191d471eefebf24091b56dbc604353cb3b8cf8cc70e448bb9ae56a272bef17a"

# the probe: flat ground in the middle of Slovakia, where the geoid lies 43 m up
PROBE_HEIGHT = 1000.0
PROBE_WINDOW = ("420000", "5430000", "420100", "5429900")
PROBE_DROP = 43.0
PROBE_TOLERANCE = 3.0


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(folder):
    """The grid in `folder`, downloaded once and never kept when it is not the known file."""
    path = os.path.join(folder, NAME)
    if os.path.exists(path) and digest(path) == SHA256:
        return path
    os.makedirs(folder, exist_ok=True)
    part = f"{path}.part"
    try:
        with urllib.request.urlopen(URL, timeout=60) as r, open(part, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
    except OSError as exc:
        raise SystemExit(f"::error::The geoid grid {URL} can't be downloaded ({exc}).") from exc
    if digest(part) != SHA256:
        os.remove(part)
        raise SystemExit(f"::error::{URL} is not the known geoid grid – its sha256 differs.")
    os.replace(part, path)
    return path


def proj_folders(env):
    """Where PROJ looks now: PROJ_DATA replaces its own folders, so they are named again."""
    if env.get("PROJ_DATA"):
        return env["PROJ_DATA"].split(os.pathsep)
    said = subprocess.run(["projinfo", "--searchpaths"], check=True, env=env, capture_output=True, text=True).stdout
    found = [line.strip() for line in said.splitlines() if os.path.exists(os.path.join(line.strip(), "proj.db"))]
    if not found:
        raise SystemExit("::error::projinfo names no folder with proj.db, so the geoid grid can't be added to it.")
    return found


def add(env, folder):
    """`env` in which PROJ finds the grid on disk."""
    fetch(folder)
    return {**env, "PROJ_DATA": os.pathsep.join([os.path.abspath(folder), *proj_folders(env)])}


def check(srs, epsg, env, work):
    """Stop when a warp with `srs` leaves the probe's heights where they were."""
    flat, out = os.path.join(work, "geoid-probe.tif"), os.path.join(work, "geoid-probe-out.tif")
    ulx, uly, lrx, lry = PROBE_WINDOW
    create = ["gdal_create", "-q", "-of", "GTiff", "-ot", "Float32", "-outsize", "20", "20", "-bands", "1"]
    create += ["-burn", str(PROBE_HEIGHT), "-a_srs", f"EPSG:{epsg}", "-a_ullr", ulx, uly, lrx, lry, flat]
    subprocess.run(create, check=True, env=env)
    subprocess.run(["gdalwarp", "-q", "-overwrite", *srs, flat, out], check=True, env=env)
    try:
        said = subprocess.run(
            ["gdallocationinfo", "-valonly", out, "10", "10"], check=True, env=env, capture_output=True, text=True
        ).stdout
    finally:
        for path in (flat, out):
            if os.path.exists(path):
                os.remove(path)
    drop = PROBE_HEIGHT - float(said.split()[0])
    if abs(drop - PROBE_DROP) > PROBE_TOLERANCE:
        raise SystemExit(
            f"::error::The geoid is not taken off: flat ground drops by {drop:.1f} m, should by {PROBE_DROP:.0f} m."
        )
    return drop
