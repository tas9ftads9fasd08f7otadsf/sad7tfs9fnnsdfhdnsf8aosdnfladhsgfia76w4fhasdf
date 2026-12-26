#!/usr/bin/env python3
"""DMR 5.0 (ETRS89) from Google Drive → an elevation model for the store.

Two BigTIFFs in the Slovakia folder under the LiDAR root, read over HTTP Range signed in as the owner.
Latency is the cost, so the window is cut into blocks read in parallel; heights
are ellipsoidal, so the EGM2008 geoid is subtracted.

Stages (`--stage`): `plan`, `read` (the only one on the network), `finish`, `all`.
With `--tiles` the window widens to whole degrees – a name promises a tile.

Usage:
    python3 workers/drive/dmr5.py --area=vysoke_tatry --grid-m=1 \\
        --out=out --asset=ugkk-vysoke_tatry.tif
    python3 workers/drive/dmr5.py --area=20,49,21,50 --grid-m=5 --tiles --out=out
    python3 workers/drive/dmr5.py --auth-check
"""

import argparse
import importlib.util
import json
import math
import os
import sys
import time
import urllib.parse
from dataclasses import dataclass

_HERE = os.path.dirname(os.path.abspath(__file__))
_WORKERS = os.path.dirname(_HERE)
_DATA = os.path.join(os.path.dirname(_WORKERS), "config")

# where DMR 5.0 lies: the country's folder under the root every country's LiDAR shares;
# DMR5_FOLDER (an id or a link) points elsewhere
ROOT_ID = "1ijMMNA52eyZlNzbYgDyntKF3f2ReQama"
COUNTRY_NAMES = ("Slovakia", "Slovensko", "SK")

# Austria's tiles, where Data · LiDAR and aerial import to Drive puts them, in its own folder
AUSTRIA_FOLDER = "1N1nyiZdpzBpgMiIEUiiDwVNyV8le63-H"
AUSTRIA_RELEASE = "20250915"


@dataclass(frozen=True)
class Model:
    """A LiDAR model read from Drive: its CRS, its heights and its cut-outs' name."""

    key: str
    label: str
    epsg: int
    # `ellipsoidal` takes the EGM2008 geoid off; `orthometric` heights stay as they are
    heights: str
    asset_prefix: str
    # a tiled model: its tiles' name prefix, how many there are, where and the override variable
    tile_prefix: str = ""
    tiles: int = 0
    place: tuple = ()
    env: str = ""


# Europe's tiled models share the 50 km EPSG:3035 grid of workers/drive/grid50.py
MODELS = {
    "dmr5": Model("dmr5", "ÚGKK DMR 5.0 (ETRS89)", 3046, "ellipsoidal", "ugkk"),
    "bev": Model(
        "bev",
        "BEV ALS DTM 1 m (Austria)",
        3035,
        "orthometric",
        "bev",
        "ALS_DTM_",
        55,
        (AUSTRIA_FOLDER, (AUSTRIA_RELEASE,)),
        "BEV_FOLDER",
    ),
    "dmr5g": Model(
        "dmr5g",
        "ČÚZK DMR 5G, 2 m grid (Czechia)",
        3035,
        "orthometric",
        "dmr5g",
        "CZ_DMR5G_",
        49,
        (ROOT_ID, ("Czech", "DMR5G 2 m grid")),
        "DMR5G_FOLDER",
    ),
    "nmtpl": Model(
        "nmtpl",
        "GUGiK NMT 1 m LiDAR grid (Poland)",
        3035,
        "orthometric",
        "nmtpl",
        "PL_NMT_",
        161,
        (ROOT_ID, ("Poland", "NMT 1 m grid")),
        "NMTPL_FOLDER",
    ),
    "itdtm": Model(
        "itdtm",
        "LiDAR DTM 1 m grid (Italy, Trentino and South Tyrol)",
        3035,
        "orthometric",
        "itdtm",
        "IT_DTM_",
        13,
        (ROOT_ID, ("Italy", "DTM 1 m grid")),
        "ITDTM_FOLDER",
    ),
    "alti3d": Model(
        "alti3d",
        "swisstopo swissALTI3D, 1 m grid (Switzerland)",
        3035,
        "orthometric",
        "alti3d",
        "CH_ALTI3D_",
        34,
        (ROOT_ID, ("Switzerland", "swissALTI3D 1 m grid")),
        "ALTI3D_FOLDER",
    ),
    "lidarhd": Model(
        "lidarhd",
        "IGN LiDAR HD, 1 m grid (France, mountains)",
        3035,
        "orthometric",
        "lidarhd",
        "FR_LIDARHD_",
        91,
        (ROOT_ID, ("France", "LiDAR HD 1 m grid")),
        "LIDARHD_FOLDER",
    ),
    "nodtm": Model(
        "nodtm",
        "Kartverket DTM1, 1 m grid (Norway, mountains)",
        3035,
        "orthometric",
        "nodtm",
        "NO_DTM1_",
        154,
        (ROOT_ID, ("Norway", "DTM1 1 m grid")),
        "NODTM_FOLDER",
    ),
    "dedgm": Model(
        "dedgm",
        "LDBV DGM1, 1 m grid (Germany, Bavarian Alps)",
        3035,
        "orthometric",
        "dedgm",
        "DE_DGM1_",
        9,
        (ROOT_ID, ("Germany", "DGM1 1 m grid")),
        "DEDGM_FOLDER",
    ),
    # LINZ's own sheets, copied as they are, so in NZTM rather than on the 50 km grid
    "nzdem": Model(
        "nzdem",
        "LINZ New Zealand LiDAR 1 m DEM (mountains)",
        2193,
        "orthometric",
        "nzdem",
        "NZ_DEM1_",
        66,
        (ROOT_ID, ("New Zealand", "LiDAR 1 m DEM")),
        "NZDEM_FOLDER",
    ),
    # the same 50 km cells, but in Canada's Lambert projection
    "cahrdem": Model(
        "cahrdem",
        "NRCan HRDEM, 1 m grid (Canada, avalanche regions)",
        3979,
        "orthometric",
        "cahrdem",
        "CA_HRDEM_",
        131,
        (ROOT_ID, ("Canada", "HRDEM 1 m grid")),
        "CAHRDEM_FOLDER",
    ),
    # and in the USA's Conus Albers
    "us3dep": Model(
        "us3dep",
        "USGS 3DEP 1 m, grid (USA, avalanche regions)",
        6350,
        "orthometric",
        "us3dep",
        "US_3DEP1M_",
        234,
        (ROOT_ID, ("USA", "3DEP 1 m grid")),
        "US3DEP_FOLDER",
    ),
}
MODEL = MODELS["dmr5"]
TIF_NAME = "dmr5_etrs89.tif"
OVR_NAME = TIF_NAME + ".ovr"


# state between stages; `--work` survives between the job's steps
STATE = "dmr5-drive-state.json"

# a reading cost estimate per SOURCE pixel (coarser grids read from overviews)
PX_PER_MIN = 24e6  # at --jobs=12
BYTES_PER_PX = 3.8


def load(name, path):
    """workers/*.py can't be imported normally; `sys.modules` keeps one connection pool."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, os.path.join(_HERE, path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


drive = load("drive_serve", "serve.py")
auth = load("drive_auth", "auth.py")
folder = load("drive_folder", "folder.py")
raster = load("dmr5_raster", "dmr5-raster.py")
geoid = load("drive_geoid", "geoid.py")

# cutting is in `dmr5-cut.py`; this file asks how to reach the data, at what cost, in
# which stages; `LOG` is one journal, so it comes from there
cut = load("dmr5_cut", "dmr5-cut.py")
LOG, log, run = cut.LOG, cut.log, cut.run
src_window, blocks, read_blocks = cut.src_window, cut.blocks, cut.read_blocks
pyramid_level = cut.pyramid_level
to_wgs84, country_tiles = cut.to_wgs84, cut.country_tiles
SRC_EPSG = cut.SRC_EPSG


def use_model(key):
    """Make `key` the model every stage reads; the cut follows its CRS."""
    global MODEL, SRC_EPSG
    if key not in MODELS:
        raise SystemExit(f'::error::"{key}" is no model; they are {", ".join(MODELS)}.')
    MODEL = MODELS[key]
    SRC_EPSG = cut.SRC_EPSG = MODEL.epsg
    return MODEL


def heights_label(geoid):
    return {"egm2008": "EGM2008 (≈ Bpv)", "none": "as in the source (orthometric)"}.get(geoid, "ellipsoidal ETRS89")


def state_path(work):
    return os.path.join(work, STATE)


# stages are separate processes – otherwise the summary keeps only the last log
_LOG_SAVED = 0


def save_state(work, state):
    global _LOG_SAVED
    state["log"] = state.get("log", []) + LOG[_LOG_SAVED:]
    _LOG_SAVED = len(LOG)
    os.makedirs(work, exist_ok=True)
    with open(state_path(work), "w") as f:
        json.dump(state, f, indent=1)


def load_state(work):
    """The state from the `plan` stage; missing means stages ran out of order."""
    p = state_path(work)
    if not os.path.exists(p):
        raise SystemExit(f"::error::{p} is missing – this stage runs only after `--stage=plan`.")
    with open(p) as f:
        return json.load(f)


def credentials():
    """The Drive sign-in from the environment, or None; an error fails loudly."""
    try:
        creds = auth.from_env()
        if creds is None:
            return None
        # the token now: when Drive won't give it, it is said here, not after an hour
        creds.token()
    except auth.AuthError as exc:
        raise SystemExit(f"::error::{exc}")
    try:
        auth.whoami(creds)
    except auth.AuthError as exc:
        # only for "which account reads"; reading goes on
        log(
            f"::warning::The account couldn't be found out ({exc}). Reading "
            f"runs signed in, the log just won't say which account."
        )
    return creds


# ids resolved once aren't looked up again in the process
_IDS = None


def pick_country(children):
    """The id of the root's subfolder named for Slovakia, case aside, or None."""
    names = {n.lower() for n in COUNTRY_NAMES}
    return next((fid for fid, name in children if name.strip().lower() in names), None)


def subfolders(creds, parent):
    """`[(id, name)]` of the folders directly in `parent`."""
    q = urllib.parse.quote(f"'{parent}' in parents and trashed = false and mimeType = '{folder.FOLDER_MIME}'")
    data = auth.api_get(
        creds,
        f"/drive/v3/files?q={q}&pageSize=1000&supportsAllDrives=true"
        f"&includeItemsFromAllDrives=true&fields=files(id,name)",
    )
    return [(f["id"], f.get("name") or "") for f in data.get("files") or []]


def model_folder(creds):
    """The folder holding DMR 5.0: DMR5_FOLDER, else the root's Slovakia folder."""
    own = os.environ.get("DMR5_FOLDER", "").strip()
    if own:
        return folder.folder_id(own)
    children = subfolders(creds, ROOT_ID)
    fid = pick_country(children)
    if fid is None:
        seen = ", ".join(sorted(n for _, n in children)) or "nothing"
        raise SystemExit(
            f"::error::The LiDAR root {ROOT_ID} has no folder named "
            f"{' or '.join(COUNTRY_NAMES)} (it holds: {seen}). Put DMR 5.0 there, "
            f"or point the variable DMR5_FOLDER at its folder."
        )
    return fid


def resolve_ids(creds):
    """The Drive folder → (model id, overview id), by name, else the largest `.tif`."""
    global _IDS
    if _IDS is not None:
        return _IDS
    if creds is None:
        raise SystemExit(
            "::error::DMR 5.0 lies in a Drive folder "
            f"(Slovakia under {ROOT_ID}) only a signed-in run can list – the Drive API "
            "serves no anonymous requests. Add the secret GDRIVE_CREDENTIALS "
            "(or the variable DRIVE_CLIENT and secrets DRIVE_SECRET / "
            'DRIVE_REFRESH): the workflow "Maintenance · Drive sign-in" '
            "makes them, from a computer `python3 workers/drive/auth.py --login`."
        )
    fid = model_folder(creds)
    files, _skipped = folder.listing(creds, fid)
    tifs = [f for f in files if f["name"].lower().endswith(".tif")]
    ovrs = [f for f in files if f["name"].lower().endswith(".ovr")]
    if not tifs:
        raise SystemExit(
            f"::error::Drive folder {fid} has not one "
            f".tif (I saw: "
            + (", ".join(f["name"] for f in files[:8]) or "nothing")
            + "). Does the signed-in account see it, and is DMR 5.0 in it?"
        )
    tif = next((f for f in tifs if f["name"] == TIF_NAME), max(tifs, key=lambda f: f["size"]))
    ovr = next(
        (f for f in ovrs if f["name"] == tif["name"] + ".ovr"), max(ovrs, key=lambda f: f["size"]) if ovrs else None
    )
    log(f"  folder {fid}: {len(files)} files")
    for f in (tif, ovr):
        if f is not None:
            log(
                f"    {f['name']}  {f['size'] / 2**30:.2f} GiB"
                + ("" if f["owned"] else "  (this account does NOT own it – the daily download limit applies)")
            )
    if ovr is None:
        # no error, but costly: coarser grids from the full 1 m raster
        log(
            f"::warning::The folder has no `{OVR_NAME}` (overviews). Coarser "
            f"grids will be read from the full 1 m raster, several times longer."
        )
    _IDS = (tif["id"], ovr["id"] if ovr else None)
    return _IDS


def tiles_folder(creds):
    """The tiled model's folder: its override variable, else its path below its base folder."""
    own = os.environ.get(MODEL.env, "").strip()
    if own:
        return folder.folder_id(own)
    fid, parts = MODEL.place
    for part in parts:
        found = folder.find_folder(creds, fid, part)
        if found is None:
            raise SystemExit(
                f'::error::{MODEL.label}: folder {fid} has no subfolder "{part}". Fill it with '
                f"Data · LiDAR and aerial import to Drive, or point {MODEL.env} at the tiles."
            )
        fid = found
    return fid


def tile_ids(creds):
    """`{name: id}` of the model's tiles on Drive; fewer than all is a warning, none an error."""
    if creds is None:
        raise SystemExit(f"::error::{MODEL.label} is read signed in only; add the Drive secrets.")
    fid = tiles_folder(creds)
    files, _skipped = folder.listing(creds, fid)
    tiles = {
        f["name"]: f["id"]
        for f in files
        if f["path"] == f["name"] and f["name"].startswith(MODEL.tile_prefix) and f["name"].endswith(".tif")
    }
    if not tiles:
        raise SystemExit(f"::error::Drive folder {fid} holds no tile of {MODEL.label} ({MODEL.tile_prefix}*.tif).")
    log(f"  folder {fid}: {len(tiles)} of {MODEL.tiles} tiles")
    if len(tiles) < MODEL.tiles:
        log(f"::warning::Only {len(tiles)} of {MODEL.tiles} tiles are on Drive; places without one read as no data.")
    return tiles


def model_ids(creds):
    """`{name the shim serves: Drive id}` of the active model's files."""
    if MODEL.tile_prefix:
        return tile_ids(creds)
    tif_id, ovr_id = resolve_ids(creds)
    ids = {TIF_NAME: tif_id}
    if ovr_id:
        ids[OVR_NAME] = ovr_id
    return ids


def serve_drive(port=0):
    """A shim over the model's files under their names (GDAL finds a sidecar by name)."""
    creds = credentials()
    base, sizes, stats = drive.serve(model_ids(creds), port, creds=creds)
    return base, sizes, stats, creds


def source_path(base, sizes, work, env):
    """What GDAL opens: DMR 5.0's one file, or a mosaic over the model's tiles."""
    if MODEL.key == "dmr5":
        return f"/vsicurl/{base}/{TIF_NAME}"
    os.makedirs(work, exist_ok=True)
    vrt = os.path.join(work, f"{MODEL.key}.vrt")
    run(["gdalbuildvrt", "-q", vrt, *(f"/vsicurl/{base}/{n}" for n in sorted(sizes))], env)
    return vrt


def auth_check():
    """Say which account reads, and whether it sees the model's files."""
    print(f"Access to {MODEL.label} on Google Drive:")
    try:
        creds = auth.from_env()
        return auth.do_check(argparse.Namespace(file=list(model_ids(creds).values())))
    except auth.AuthError as exc:
        print(f"::error::{exc}")
        return 2


def geoid_env(env, work):
    """`env` with the geoid grid on disk, tried on a tiny raster."""
    os.makedirs(work, exist_ok=True)
    env = geoid.add(env, os.path.join(work, "proj"))
    drop = geoid.check(cut.above_sea(), SRC_EPSG, env, work)
    log(f"  geoid grid: flat ground drops by {drop:.1f} m")
    return env


def open_source(args):
    """The Drive shim + the opened raster: (src, env, info, native_m, stats, creds)."""
    log(f"Opening {MODEL.label} on Drive through a local shim…")
    base, sizes, stats, creds = serve_drive(args.port)
    log(f"  access: {auth.describe(creds)}")
    for name, size in list(sizes.items())[:4]:
        log(f"  {name}: {size / 2**30:.2f} GiB")
    if len(sizes) > 4:
        log(f"  … {len(sizes)} files, {sum(sizes.values()) / 2**30:.1f} GiB in all")
    env = drive.gdal_env()
    if args.geoid == "egm2008":
        # before the hour of reading: a warp without the grid keeps the heights, silently
        env = geoid_env(env, args.work)
    src = source_path(base, sizes, args.work, env)

    t0 = time.time()
    info = json.loads(run(["gdalinfo", "-json", "-nomd", src], env).stdout)
    ov = [o["size"] for o in info["bands"][0].get("overviews", [])]
    log(
        f"  opened in {time.time() - t0:.1f} s: "
        f"{info['size'][0]:,} × {info['size'][1]:,} px, "
        f"grid {abs(info['geoTransform'][1]):g} m, {len(ov)} overview levels"
    )
    if not ov:
        log(
            "::warning::No overviews found – coarser grids will be computed from the full 1 m raster, several times longer."
        )
    return src, env, info, abs(info["geoTransform"][1]), stats, creds


def drive_totals(state, stats):
    """Add what came from Drive in this stage to the earlier ones."""
    if stats is None:
        return state.get("drive_bytes", 0), state.get("drive_requests", 0)
    with stats["lock"]:
        req, got = stats["requests"], stats["bytes"]
    state["drive_bytes"] = state.get("drive_bytes", 0) + got
    state["drive_requests"] = state.get("drive_requests", 0) + req
    return state["drive_bytes"], state["drive_requests"]


def stage_plan(args):
    """Open the source, compute the window and blocks, and say what it will cost."""
    src, env, info, native_m, stats, creds = open_source(args)
    os.makedirs(args.out, exist_ok=True)
    os.makedirs(args.work, exist_ok=True)
    wkt_file = os.path.join(args.work, "src.wkt")
    with open(wkt_file, "w") as f:
        f.write((info.get("coordinateSystem") or {}).get("wkt", ""))

    area_name, bbox = raster.resolve_area(args.area)

    # `--tiles` widens to whole degrees: `N49E020.tif` promises a whole one
    tiles_out = bbox is None or args.tiles
    if bbox is not None and args.tiles:
        w, s, e, n = bbox
        bbox = (float(math.floor(w)), float(math.floor(s)), float(math.ceil(e)), float(math.ceil(n)))
        deg = int((bbox[2] - bbox[0]) * (bbox[3] - bbox[1]))
        area_name += f" → whole degrees {bbox[0]:g},{bbox[1]:g}…{bbox[2]:g},{bbox[3]:g} ({deg} tiles)"

    log(f"Area: {area_name}, target grid {args.grid_m:g} m")

    if bbox is None:
        box = (
            info["geoTransform"][0],
            info["geoTransform"][3] + info["geoTransform"][5] * info["size"][1],
            info["geoTransform"][0] + info["geoTransform"][1] * info["size"][0],
            info["geoTransform"][3],
        )
    else:
        box = src_window(bbox, wkt_file, info, env)
    parts, (nx, ny) = blocks(box, args.grid_m, args.jobs)

    km_x, km_y = (box[2] - box[0]) / 1000, (box[3] - box[1]) / 1000
    area_m2 = (box[2] - box[0]) * (box[3] - box[1])
    cells = area_m2 / args.grid_m**2

    # the cost is pixels coming from Drive, from the coarsest overview still finer (`cut.pyramid_level`)
    ovr_level, read_m = pyramid_level(info, native_m, args.grid_m)
    src_px = area_m2 / read_m**2

    # measured at `--jobs=12`; over ~16 threads Drive answers 403
    rate = PX_PER_MIN * min(args.jobs, 16) / 12.0
    est_min = src_px / max(rate, 1.0)
    est_gb = src_px * BYTES_PER_PX / 1e9
    asset = args.asset or f"{MODEL.asset_prefix}-{args.area}.tif"

    print("── Reading plan from Drive ──────────────────────────")
    print(f"  area            {area_name}")
    print(f"  window          {km_x:.1f} × {km_y:.1f} km ({km_x * km_y:.0f} km²) in EPSG:{SRC_EPSG}")
    print(f"  target grid     {args.grid_m:g} m → {cells / 1e6:.1f} M cells")
    print(
        f"  read from       {read_m:g} m "
        + ("(full resolution)" if read_m == native_m else f"(overview, level {ovr_level})")
        + f" → {src_px / 1e6:.1f} M px"
    )
    # the resampling: the difference between a grid in the shading and smooth relief
    print(f"  resampling      {cut.read_args(args.grid_m, read_m, ovr_level)[1]}")
    print(f"  blocks          {len(parts)} ({nx}×{ny}), {args.jobs} at once")
    print(f"  estimate        ~{est_min:.0f} min, ~{est_gb:.2f} GB from Drive")
    print("  output          " + (f"1° tiles into {args.out}/" if tiles_out else f"{args.out}/{asset}"))
    print("  heights         " + heights_label(args.geoid))
    print("─────────────────────────────────────────────────────", flush=True)
    if est_min > 120:
        print(
            f"::warning::Reading is estimated at ~{est_min / 60:.1f} h. It "
            f"goes faster with a smaller area or a coarser grid (--grid-m)."
        )

    state = {
        "area": args.area,
        "area_name": area_name,
        # how the data was reached – what was really used
        "drive_auth": auth.describe(creds),
        "bbox": list(bbox) if bbox is not None else None,
        "box": list(box),
        "blocks": [list(p) for p in parts],
        "grid_m": args.grid_m,
        "native_m": native_m,
        # read from: computed in the plan, used in the `read` stage
        "read_m": read_m,
        "ovr_level": ovr_level,
        "tiles": tiles_out,
        "geoid": args.geoid,
        "asset": asset,
        "src_px": list(info["size"]),
        "cells": cells,
        "est_min": est_min,
    }

    # half-read blocks fit only the same plan: a block is known by its number
    old = None
    if os.path.exists(state_path(args.work)):
        with open(state_path(args.work)) as f:
            old = json.load(f)
    same = old is not None and all(old.get(k) == state[k] for k in ("box", "blocks", "grid_m", "geoid"))
    stale = [f for f in os.listdir(args.work) if f.startswith(("block-", "blok-")) and f.endswith((".tif", ".part"))]
    if stale and not same:
        for f in stale:
            os.remove(os.path.join(args.work, f))
        log(f"  the plan changed – {len(stale)} earlier blocks dropped")
    elif stale:
        log(f"  {len(stale)} blocks from an earlier try fit this plan and won't be read again")

    if same and old.get("t_start"):
        state["t_start"] = old["t_start"]
        state["drive_bytes"] = old.get("drive_bytes", 0)
        state["drive_requests"] = old.get("drive_requests", 0)
        state["log"] = old.get("log", [])
    else:
        state["t_start"] = time.time()
    drive_totals(state, stats)
    save_state(args.work, state)
    return state


def stage_read(args, state):
    """Blocks from Drive to disk – the only stage on the network, and the long one."""
    src, env, _info, _native, stats, creds = open_source(args)
    state["drive_auth"] = auth.describe(creds)
    parts = [tuple(p) for p in state["blocks"]]
    log(f"  {len(parts)} blocks, {args.jobs} at once, target grid {state['grid_m']:g} m")
    read_blocks(
        src,
        parts,
        state["grid_m"],
        args.work,
        args.jobs,
        env,
        state["native_m"],
        state.get("read_m"),
        state.get("ovr_level"),
    )
    got, req = drive_totals(state, stats)
    log(f"From Drive so far {got / 1e9:.2f} GB in {req:,} requests")
    save_state(args.work, state)
    return state


def stage_finish(args, state):
    """Blocks on disk → a COG or 1° tiles, off the network."""
    env = drive.gdal_env()
    if state["geoid"] == "egm2008":
        env = geoid_env(env, args.work)
    parts = sorted(
        os.path.join(args.work, f)
        for f in os.listdir(args.work)
        if f.startswith(("block-", "blok-")) and f.endswith(".tif")
    )
    if not parts:
        raise SystemExit(f"::error::{args.work} has not one block – the `read` stage didn't run or failed.")
    if len(parts) != len(state["blocks"]):
        raise SystemExit(
            f"::error::There are {len(parts)} blocks on disk, the plan has "
            f"{len(state['blocks'])}. A mosaic with a hole would be filled "
            f"with zeros, and zero is sea on the map – run `read` again."
        )
    log(f"Assembling {len(parts)} blocks, {sum(os.path.getsize(p) for p in parts) / 1048576:.0f} MB on disk")

    if state["tiles"]:
        # the window widened to whole degrees; `None` = the whole country
        country_tiles(parts, args.out, args.work, env, state["geoid"], window=state["bbox"], grid_m=state["grid_m"])
        made = sorted(f for f in os.listdir(args.out) if f.endswith(".tif"))
        log(f"Done: {len(made)} tiles in {args.out}")
    else:
        dest = to_wgs84(
            parts,
            os.path.join(args.out, state["asset"]),
            state["bbox"],
            state["grid_m"],
            args.work,
            env,
            state["geoid"],
        )
        made = [os.path.basename(dest)]

    # blocks only now: until then they are the only data read
    for p in parts:
        os.remove(p)
    state["made"] = made
    save_state(args.work, state)
    return state


def write_summary(path, state):
    got = state.get("drive_bytes", 0)
    req = state.get("drive_requests", 0)
    made = state.get("made", [])
    with open(path, "w") as f:
        f.write(f"## {MODEL.label} from Drive\n\n")
        f.write("| item | value |\n|---|---|\n")
        f.write(f"| area | {state['area_name']} |\n")
        f.write(f"| grid | {state['grid_m']:g} m |\n")
        f.write(
            f"| window | {(state['box'][2] - state['box'][0]) / 1000:.1f} × "
            f"{(state['box'][3] - state['box'][1]) / 1000:.1f} km, "
            f"{len(state['blocks'])} blocks |\n"
        )
        f.write(
            f"| source | {state['src_px'][0]:,}×{state['src_px'][1]:,} px "
            f"@ {state['native_m']:g} m, EPSG:{SRC_EPSG} |\n"
        )
        f.write(f"| heights | {heights_label(state['geoid'])} |\n")
        f.write(f"| from Drive | {got / 1e9:.2f} GB / {req:,} requests |\n")
        f.write(f"| access | {state.get('drive_auth', '?')} |\n")
        f.write(
            f"| duration | {(time.time() - state['t_start']) / 60:.1f} min (estimated {state['est_min']:.0f} min) |\n"
        )
        f.write(f"| output | {', '.join(f'`{m}`' for m in made[:12]) or '–'} |\n")
        f.write(
            "\n<details><summary>Log</summary>\n\n```\n"
            + "\n".join(state.get("log", []) + LOG[_LOG_SAVED:])
            + "\n```\n\n</details>\n"
        )


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument(
        "--area",
        default="whole_country",
        help="a key of `areas` in config/map-settings.json, `whole_country`, or a bbox W,S,E,N",
    )
    ap.add_argument("--grid-m", type=float, default=1.0)
    ap.add_argument("--out", default="out")
    ap.add_argument("--work", default="drive-work")
    ap.add_argument(
        "--asset",
        default=None,
        help="the result's name for a cut-out; default ugkk-<area>.tif. "
        "Required with a bbox in --area – the build can't ask "
        "for `ugkk-20,49,21,50.tif`.",
    )
    ap.add_argument(
        "--jobs",
        type=int,
        default=12,
        help="how many blocks are read at once; over ~16 Drive answers 403 and waiting costs more than it gains",
    )
    ap.add_argument("--model", choices=tuple(MODELS), default="dmr5", help="which LiDAR on Drive to read")
    ap.add_argument(
        "--geoid",
        choices=("egm2008", "ellipsoid", "elipsoid", "none"),
        default="egm2008",
        help="ellipsoidal heights: take the geoid off or not; an orthometric model always gets none",
    )
    ap.add_argument(
        "--tiles",
        action="store_true",
        help="output 1° tiles (dem-dmr5) for a cut-out too – the "
        "window widens to whole degrees. Otherwise a cut-out "
        "is one COG (dem-ugkk).",
    )
    ap.add_argument(
        "--stage",
        choices=("all", "plan", "read", "finish"),
        default="all",
        help="which stage to run; they share state through --work",
    )
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--probe-only", action="store_true", help="only open the source and print what is in it")
    ap.add_argument(
        "--auth-check",
        action="store_true",
        help="say which account reads from Drive and whether it sees both files; nothing is read",
    )
    ap.add_argument("--summary", default=None)
    args = ap.parse_args()
    use_model(args.model)
    if MODEL.heights == "orthometric":
        args.geoid = "none"

    if args.auth_check:
        return auth_check()

    if args.probe_only:
        _src, _env, info, native_m, _stats, _creds = open_source(args)
        log(f"  CRS: {(info.get('coordinateSystem') or {}).get('wkt', '')[:80]}…")
        log(f"  origin: {info['geoTransform'][0]}, {info['geoTransform'][3]}")
        for i, o in enumerate(info["bands"][0].get("overviews", [])):
            w, h = o["size"]
            log(f"    level {i}: {w:,} × {h:,} px = {native_m * info['size'][0] / w:.0f} m")
        return 0

    # stages chain top down; `all` is all three in one process
    state = None
    if args.stage in ("all", "plan"):
        state = stage_plan(args)
    if args.stage in ("all", "read"):
        state = stage_read(args, state or load_state(args.work))
    if args.stage in ("all", "finish"):
        state = stage_finish(args, state or load_state(args.work))
        got, req = state.get("drive_bytes", 0), state.get("drive_requests", 0)
        log(
            f"From Drive came {got / 1e9:.2f} GB in {req:,} requests, "
            f"the whole run {(time.time() - state['t_start']) / 60:.1f} min"
        )

    if args.summary:
        write_summary(args.summary, state or load_state(args.work))
    return 0


if __name__ == "__main__":
    sys.exit(main())
