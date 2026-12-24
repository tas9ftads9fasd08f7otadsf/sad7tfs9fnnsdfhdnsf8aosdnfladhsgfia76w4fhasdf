#!/usr/bin/env python3
"""A country's raw map data, LiDAR terrain or aerial photos, copied to Drive a batch a run, checked by md5.

python3 workers/drive/raw.py --check --source=austria --root=<id> --aerial-root=<id>
python3 workers/drive/raw.py --next --source=austria --root=<id> --batch-file=b.txt --output=o.txt
python3 workers/drive/raw.py --copy --source=austria --root=<id> --batch-file=b.txt
"""

import argparse
import hashlib
import importlib.util
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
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


auth = load("drive_auth", "auth.py")
folder = load("drive_folder", "folder.py")
accounts = load("drive_accounts", "accounts.py")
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

MAX_FILES = 500
# a batch is downloaded whole before the last upload, so it must fit the runner's disk
MAX_BYTES = 12_000_000_000
CHUNK = 8 * 1024 * 1024
TRIES = 6
JOBS = 8


def log(msg):
    print(msg, flush=True)


def source_or_die(text):
    """A source by key or by its label in the workflow's dropdown."""
    for s in SOURCES:
        if text in (s.key, s.label):
            return s
    names = ", ".join(f'"{s.label}"' for s in SOURCES)
    raise SystemExit(f'::error::"{text}" is no source; they are {names}.')


def remote_size(url, opener=urllib.request.urlopen, sleep=time.sleep):
    """The source's Content-Length of a file; a missing file is an error, not zero bytes."""
    for attempt in range(1, TRIES + 1):
        req = urllib.request.Request(url, method="HEAD")
        try:
            with opener(req, timeout=60) as resp:
                return int(resp.headers["Content-Length"])
        except urllib.error.HTTPError as exc:
            raise SystemExit(f"::error::The source answers {exc.code} for {url}.") from exc
        except (OSError, urllib.error.URLError) as exc:
            # a dropped name lookup or connection must not end the whole runner
            log(f"  {url}: size, attempt {attempt} broke off: {exc}")
            sleep(min(2**attempt, 60))
    raise SystemExit(f"::error::The source gave no size for {url} in {TRIES} tries.")


def md5_of(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def fetch(url, dest, size, opener=urllib.request.urlopen, sleep=time.sleep):
    """Download to `dest` through `.part`, resuming after a drop; the size must match the source's."""
    part = dest + ".part"
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    if os.path.exists(part) and os.path.getsize(part) > size:
        os.remove(part)
    last = 0
    for attempt in range(1, TRIES + 1):
        have = os.path.getsize(part) if os.path.exists(part) else 0
        if have == size:
            break
        req = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})
        try:
            with opener(req, timeout=120) as resp:
                # a server ignoring Range sends the whole file again
                mode = "ab" if have and resp.status == 206 else "wb"
                got = have if mode == "ab" else 0
                with open(part, mode) as out:
                    for block in iter(lambda: resp.read(CHUNK), b""):
                        out.write(block)
                        got += len(block)
                        if got - last >= 1 << 30:
                            last = got
                            log(f"  {os.path.basename(dest)}: {got / 2**30:.1f} of {size / 2**30:.1f} GiB")
        except (OSError, urllib.error.URLError) as exc:
            log(f"  {os.path.basename(dest)}: attempt {attempt} broke off: {exc}")
            sleep(min(2**attempt, 60))
    got = os.path.getsize(part) if os.path.exists(part) else 0
    if got != size:
        raise SystemExit(f"::error::{os.path.basename(dest)}: {got} bytes downloaded, the source says {size}.")
    os.replace(part, dest)
    return size


def read_range(url, start, length, opener=urllib.request.urlopen, sleep=time.sleep):
    """Exactly `length` bytes of the source from `start`, retried after a drop."""
    for attempt in range(1, TRIES + 1):
        req = urllib.request.Request(url, headers={"Range": f"bytes={start}-{start + length - 1}"})
        try:
            with opener(req, timeout=120) as resp:
                # a 200 is the whole file, so only its head is the asked block
                if resp.status != 206 and start:
                    raise SystemExit(f"::error::The source ignores Range for {url}; it can't be streamed.")
                body = resp.read(length)
            if len(body) == length:
                return body
            log(f"  {url}: {len(body)} of {length} bytes at {start}, attempt {attempt}")
        except (OSError, urllib.error.URLError) as exc:
            log(f"  {url}: attempt {attempt} at {start} broke off: {exc}")
        sleep(min(2**attempt, 60))
    raise SystemExit(f"::error::{url}: no {length} bytes at {start} in {TRIES} attempts.")


class Hashed:
    """A reader that hashes each byte once, in order, however often Drive asks for a block again."""

    def __init__(self, read):
        self.read_block, self.md5, self.done = read, hashlib.md5(), 0

    def __call__(self, start, length):
        body = self.read_block(start, length)
        if start > self.done:
            raise RuntimeError(f"block at {start} skips bytes {self.done}–{start - 1}; the md5 can't follow")
        if start + len(body) > self.done:
            self.md5.update(body[self.done - start :])
            self.done = start + len(body)
        return body

    def hexdigest(self):
        return self.md5.hexdigest()


def stream(pool, src, fid, item, opener=urllib.request.urlopen):
    """One file from the source straight into Drive, block by block; `(name, size, md5)`."""
    name, url, size = item[0], item[1], int(item[2])
    hashed = Hashed(lambda start, length: read_range(url, start, length, opener))
    # a twin or a broken copy from before goes first, so one copy is left
    for old in folder.files_named(pool.accounts[0].creds, fid, name):
        pool.delete(old["id"])
    pool.upload(size, lambda creds: folder.upload_stream(creds, hashed, size, name, fid, src.note))
    if hashed.done != size:
        raise RuntimeError(f"{name}: {hashed.done} of {size} bytes went to Drive")
    return name, size, hashed.hexdigest()


def run(cmd):
    """A tool's run for a builder; its error's tail goes into the exception."""
    done = subprocess.run(cmd, capture_output=True, text=True)
    if done.returncode != 0:
        tail = (done.stderr or done.stdout).strip().splitlines()[-3:]
        raise RuntimeError(f"{cmd[0]} failed ({done.returncode}): " + " | ".join(tail))
    return done.stdout


def warp_cell(parts, dest, n, e, res, src_epsg, grid=3035):
    """Rasters → one 50 km COG on the cell's exact grid in `grid`; later parts paint over earlier."""
    srs = ["-s_srs", f"EPSG:{src_epsg}"] if src_epsg else []
    run(
        [
            "gdalwarp",
            "-q",
            "-overwrite",
            *srs,
            "-t_srs",
            f"EPSG:{grid}",
            "-te",
            str(e),
            str(n),
            str(e + 50_000),
            str(n + 50_000),
            "-tr",
            str(res),
            str(res),
            "-r",
            "bilinear",
            "-dstnodata",
            "-9999",
            "-ot",
            "Float32",
            "-multi",
            "-wo",
            "NUM_THREADS=ALL_CPUS",
            "-of",
            "COG",
            "-co",
            "COMPRESS=DEFLATE",
            "-co",
            "PREDICTOR=3",
            "-co",
            "BIGTIFF=YES",
            "-co",
            "NUM_THREADS=ALL_CPUS",
            *parts,
            dest,
        ]
    )
    return dest


def copies_in(files):
    """`{name: [{id, size, md5}]}` of the files directly in the folder; Drive allows twins."""
    out = {}
    for f in files:
        if f["path"] == f["name"]:
            raw = f.get("raw") or {}
            out.setdefault(f["name"], []).append(
                {"id": f["id"], "size": f["size"], "md5": raw.get("md5Checksum") or ""}
            )
    return out


def held_at(files, since):
    """The files that were on Drive at `since`, the run's start in UTC; all of them without it."""
    return [f for f in files if not since or ((f.get("raw") or {}).get("createdTime") or "") < since]


def sized(names, urls, budget):
    """`(name, url, size)` of the head of `names` past `budget`, sizes asked a few at a time."""
    # a HEAD to a slow source takes seconds, so files beyond the batch aren't asked
    out, total, step = [], 0, JOBS * 4
    with ThreadPoolExecutor(JOBS) as heads:
        for i in range(0, len(names), step):
            part = names[i : i + step]
            for name, size in zip(part, heads.map(lambda n: remote_size(urls[n]), part)):
                out.append((name, urls[name], size))
                total += size
            if total > budget:
                break
    return out


def plan(names, copies, max_files):
    """The next names Drive lacks (or holds twice), and how many it lacks in all."""
    missing = [n for n in names if len(copies.get(n, [])) != 1]
    return missing[:max_files], len(missing)


def cut(sized, max_bytes):
    """The longest head of `[(name, url, size)]` within `max_bytes`, at least one file."""
    out, total = [], 0
    for item in sized:
        if out and total + item[2] > max_bytes:
            break
        out.append(item)
        total += item[2]
    return out


def verify(found, size, md5):
    """Why the copy on Drive is not the file, or "" when it is."""
    if len(found) != 1:
        return f"Drive holds {len(found)} files of the name, not one"
    if found[0]["size"] != size:
        return f"Drive holds {found[0]['size']} bytes, the file has {size}"
    if found[0]["md5"] != md5:
        return f"Drive's md5 {found[0]['md5'] or '(none)'} is not the file's {md5}"
    return ""


def access_problem(info):
    """Why the signed-in account can't put files into the folder, or "" when it can."""
    if info.get("mimeType") != folder.FOLDER_MIME:
        return f'"{info.get("name", "?")}" is not a folder'
    if info.get("trashed"):
        return f'folder "{info.get("name", "?")}" is in the trash'
    if not (info.get("capabilities") or {}).get("canAddChildren"):
        return f'this account may not add files to folder "{info.get("name", "?")}"; share it as editor'
    return ""


def space_problem(free, largest, total):
    """`(level, message)` for the free space, `("", "")` when every file fits."""
    if free is None or free >= total:
        return "", ""
    gb = f"{free / 1e9:.1f} GB free"
    if free < largest:
        return "error", f"{gb} on Drive, the largest file needs {largest / 1e9:.1f} GB"
    return "warning", f"{gb} on Drive, all files need {total / 1e9:.0f} GB; the chain will stop on a full Drive"


def pool_or_die():
    """Every uploading account, measured; the first also lists and checks the folder."""
    pool = accounts.pool_from_env(log)
    if not pool.accounts:
        raise SystemExit(
            "::error::No Drive sign-in: set GDRIVE_CREDENTIALS, or DRIVE_CLIENT "
            "with DRIVE_SECRET and DRIVE_REFRESH (Maintenance · Drive sign-in)."
        )
    return pool


def total_free(pool):
    """Free bytes of all accounts together, or None when one has no limit."""
    frees = [a.free for a in pool.accounts]
    return None if None in frees else sum(frees)


def base_of(src, root):
    return src.base or root


def root_of(src, args):
    """The root folder of the source's kind."""
    root = args.aerial_root if src.kind == "aerial" else args.root
    if not root:
        flag = "--aerial-root" if src.kind == "aerial" else "--root"
        raise SystemExit(f"::error::{src.label} needs {flag}, the Drive folder its countries go in.")
    return root


def target(creds, src, root):
    """The folder the source's files go into, made when missing."""
    parts = list(src.path) if src.base else [src.country, *src.path]
    return folder.ensure_path(creds, folder.folder_id(base_of(src, root)), parts)


def outputs(count, left, covered=None, wait=False):
    """The `key=value` lines `--next` hands the workflow; `covered` is what the whole run takes on."""
    covered = count if covered is None else covered
    lines = [f"count={count}", f"left={left}", f"more={'true' if left > covered else 'false'}"]
    # every account is at its daily limit: the chain waits instead of failing
    return lines + ["wait=true"] if wait else lines


def write_lines(path, lines):
    # helpers print their own news to stdout, which GitHub refuses among a step's outputs
    with open(path, "a", encoding="utf-8") as f:
        f.write("".join(line + "\n" for line in lines))


def do_check(args):
    src = source_or_die(args.source)
    pool = pool_or_die()
    fid = folder.folder_id(base_of(src, root_of(src, args)))
    for account in pool.accounts:
        if not folder_writable(account, fid):
            return 1
    for line in pool.report():
        log(line)
    free = total_free(pool)
    level, msg = space_problem(free, src.largest, src.total)
    if level:
        log(f"::{level}::{msg}.")
    else:
        log("free space: " + ("no limit" if free is None else f"{free / 1e9:.0f} GB"))
    return 1 if level == "error" else 0


def folder_writable(account, fid):
    """Whether the account may put files into the folder, saying why not."""
    who = account.email
    log(f"signed in as {who}")
    try:
        info = auth.api_get(
            account.creds,
            f"/drive/v3/files/{fid}?supportsAllDrives=true&fields=id,name,mimeType,trashed,capabilities(canAddChildren)",
        )
    except auth.AuthError as exc:
        log(f"::error::{who} can't open Drive folder {fid}: {exc}. Share the folder with {who} as editor.")
        return False
    why = access_problem(info)
    if why:
        log(f"::error::Drive folder {fid}: {why}.")
        return False
    log(f'folder "{info.get("name")}" ({fid}) is writable by {who}')
    return True


def do_next(args):
    src = source_or_die(args.source)
    if args.shards > 1 and not (src.build or src.stream_bytes):
        raise SystemExit(f"::error::{src.label} is copied by one runner; a grid or a stream runs on several.")
    pool = pool_or_die()
    creds = pool.accounts[0].creds
    fid = target(creds, src, root_of(src, args))
    room = pool.room()
    for line in pool.report():
        log(line)
    files = src.files()
    urls = dict(files)
    listing = folder.listing(creds, fid, extra="createdTime")[0]
    now = copies_in(listing)
    # a runner done while others start would shift their lists, and two would build one file
    todo, left = plan([n for n, _ in files], copies_in(held_at(listing, args.since)), args.max_files * args.shards)
    covered, mine = None, todo
    if src.build:
        # a built file has no size until it is built; each runner of the run takes its own cells
        first = args.shard * src.per_run
        # a cell is built for hours, so it starts only when an account can take its largest
        mine = [n for n in todo[first : first + src.per_run] if len(now.get(n, [])) != 1]
        batch = [(n, "", 0) for n in mine] if room >= src.largest else []
        covered = args.shards * src.per_run
    else:
        # streaming runners split the files and today's room; what a byte cut leaves, the next run takes
        mine = [n for n in todo[args.shard :: args.shards] if len(now.get(n, [])) != 1]
        if args.shards > 1:
            covered, room = 0, room // args.shards
        budget = min(src.stream_bytes or args.max_bytes, room)
        batch = [b for b in cut(sized(mine, urls, budget), budget) if b[2] <= room]
    runner = f", runner {args.shard + 1} of {args.shards}" if args.shards > 1 else ""
    log(
        f"{src.label}: {len(files)} files, {left} not on Drive{runner}, this run copies {len(batch)} "
        f"({sum(b[2] for b in batch) / 1e9:.2f} GB)"
    )
    with open(args.batch_file, "w", encoding="utf-8") as f:
        f.write("".join(f"{n}\t{u}\t{s}\n" for n, u, s in batch))
    lines = outputs(len(batch), left, covered, wait=bool(mine) and not batch)
    for line in lines:
        log(line)
    if args.output:
        write_lines(args.output, lines)
    return 0


def do_copy(args):
    src = source_or_die(args.source)
    pool = pool_or_die()
    creds = pool.accounts[0].creds
    fid = target(creds, src, root_of(src, args))
    with open(args.batch_file, encoding="utf-8") as f:
        batch = [line.rstrip("\n").split("\t") for line in f if line.strip()]
    t0, sent = time.time(), []
    if src.stream_bytes:
        failed, full = 0, 0
        with ThreadPoolExecutor(src.streams) as streams:
            jobs = [(item[0], streams.submit(stream, pool, src, fid, item)) for item in batch]
            for i, (name, job) in enumerate(jobs, 1):
                # a file that fails leaves the others to finish and be checked
                try:
                    done = job.result()
                except folder.AccountFull as exc:
                    full += 1
                    log(f"::warning::{name}: {exc}")
                    continue
                except (SystemExit, RuntimeError, OSError, auth.AuthError) as exc:
                    failed += 1
                    log(f"::error::{name}: {exc}")
                    continue
                sent.append(done)
                log(f"  {i}/{len(batch)} on Drive: {name}, {done[1] / 1e9:.2f} GB, {time.time() - t0:.0f} s")
        wait_out(args, full)
        return checked(pool, src, fid, sent) or (1 if failed else 0)
    before = copies_in(folder.listing(creds, fid)[0])

    def download(item):
        name, url, size = item
        if src.build:
            work = os.path.join(args.out, "build")
            os.makedirs(work, exist_ok=True)
            return src.build(name, work, sys.modules[__name__])
        path = os.path.join(args.out, name)
        fetch(url, path, int(size))
        return path

    # downloads run ahead in threads, a build alone; uploads stay in this one, sharing the token
    with ThreadPoolExecutor(1 if src.build else JOBS) as downloads:
        for i, path in enumerate(downloads.map(download, batch), 1):
            name = os.path.basename(path)
            size, md5 = os.path.getsize(path), md5_of(path)
            put = folder.upload_clobber if name in before else folder.upload
            try:
                pool.upload(size, lambda c, put=put, path=path, name=name: put(c, path, name, fid, src.note))
            except folder.AccountFull as exc:
                # what is left stays off Drive, so the run after the wait copies it
                log(f"::warning::{name}: {exc}")
                wait_out(args, 1)
                return checked(pool, src, fid, sent)
            os.remove(path)
            sent.append((name, size, md5))
            if i % 50 == 0 or i == len(batch) or size > 1e9:
                log(f"  {i}/{len(batch)} on Drive, {time.time() - t0:.0f} s")
    return checked(pool, src, fid, sent)


def wait_out(args, full):
    """Tell the chain to wait for the daily limit when files found every account full."""
    if full and args.output:
        write_lines(args.output, ["wait=true"])


def checked(pool, src, fid, sent):
    """1 when a copy on Drive is not its file, deleting it so the next run copies it again."""
    after = copies_in(folder.listing(pool.accounts[0].creds, fid, extra="md5Checksum")[0])
    bad = 0
    for name, size, md5 in sent:
        why = verify(after.get(name, []), size, md5)
        if why:
            bad += 1
            log(f"::error::{name}: {why}; deleted, so the next run copies it again.")
            for copy in after.get(name, []):
                pool.delete(copy["id"])
    if bad:
        return 1
    log(f"{len(sent)} files of {src.label} on Drive, each checked by size and md5 ✓")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--check", action="store_true", help="check sign-in, folder access and space")
    what.add_argument("--next", action="store_true", help="pick the next batch")
    what.add_argument("--copy", action="store_true", help="copy the batch to Drive and check it there")
    ap.add_argument("--source", required=True, help="a key or the workflow's label")
    ap.add_argument("--root", default="", help="the Drive folder of LiDAR's countries, a link or an id")
    ap.add_argument("--aerial-root", default="", help="the Drive folder of aerial photos' countries")
    ap.add_argument("--max-files", type=int, default=MAX_FILES)
    ap.add_argument("--max-bytes", type=int, default=MAX_BYTES)
    ap.add_argument("--batch-file", default="batch.tsv")
    ap.add_argument("--output", default="", help="the file key=value lines for the workflow go to")
    ap.add_argument("--out", default="dl")
    ap.add_argument("--shard", type=int, default=0, help="with --next, this runner's place in the run, from 0")
    ap.add_argument("--shards", type=int, default=1, help="with --next, how many runners build or stream at once")
    ap.add_argument("--since", default="", help="with --next, the run's start in UTC, one for all its runners")
    args = ap.parse_args(argv)
    if args.max_files < 1 or args.max_bytes < 1:
        raise SystemExit("::error::--max-files and --max-bytes must be at least 1.")
    if not 0 <= args.shard < args.shards:
        raise SystemExit(f"::error::--shard {args.shard} is not among --shards {args.shards} (0 to {args.shards - 1}).")
    if args.check:
        return do_check(args)
    if args.next:
        return do_next(args)
    return do_copy(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (auth.AuthError, RuntimeError) as exc:
        print(f"::error::{exc}")
        sys.exit(1)
