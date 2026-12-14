#!/usr/bin/env python3
"""BEV's 1 m LiDAR terrain of Austria (ALS DTM), copied to a Drive folder one tile at a time.

python3 workers/drive/austria.py --next --folder=<id> [--release=20250915]
python3 workers/drive/austria.py --fetch --tile=<name> --out=dl
python3 workers/drive/austria.py --put --tile=<name> --file=dl/<name> --folder=<id>
"""

import argparse
import hashlib
import importlib.util
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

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

BASE = "https://data.bev.gv.at/download/ALS/DTM"
RELEASE = "20250915"

# the 50 km EPSG:3035 cells BEV publishes, by south-west corner; every other cell answers 404
CELLS = (
    (2550000, 4650000),
    *((2600000, e) for e in range(4300000, 4750001, 50000)),
    *((2650000, e) for e in range(4250000, 4800001, 50000)),
    *((2700000, e) for e in range(4250000, 4800001, 50000)),
    *((2750000, e) for e in range(4500000, 4850001, 50000)),
    *((2800000, e) for e in range(4500000, 4800001, 50000)),
    *((2850000, e) for e in range(4600000, 4800001, 50000)),
)
TILES = tuple(f"ALS_DTM_CRS3035RES50000mN{n}E{e}.tif" for n, e in CELLS)

# release 20250915; a later release only shifts these a little
LARGEST_TILE = 8_200_000_000
ALL_TILES = 264_000_000_000

CHUNK = 8 * 1024 * 1024
TRIES = 6


def log(msg):
    print(msg, flush=True)


def tile_url(release, name):
    return f"{BASE}/{release}/{name}"


def known_or_die(name):
    """A typo in a tile name is an error, not a missing tile."""
    if name in TILES:
        return name
    raise SystemExit(f'::error::"{name}" is not one of BEV\'s {len(TILES)} tiles.')


def remote_size(url, opener=urllib.request.urlopen):
    """BEV's Content-Length of a tile; a missing tile is an error, not zero bytes."""
    req = urllib.request.Request(url, method="HEAD")
    try:
        with opener(req, timeout=60) as resp:
            return int(resp.headers["Content-Length"])
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"::error::BEV answers {exc.code} for {url}. Is the release date right?") from exc


def pick(sizes, copied):
    """The first tile whose copy on Drive is missing or of another size, and how many are left."""
    left = [n for n in TILES if copied.get(n) != sizes[n]]
    return (left[0] if left else ""), len(left)


def on_drive(creds, parent, name):
    """Files of `name` in `parent` with size and md5; Drive allows several of one name."""
    q = urllib.parse.quote(f"'{parent}' in parents and trashed = false and name = '{name}'")
    data = auth.api_get(
        creds,
        f"/drive/v3/files?q={q}&pageSize=100"
        f"&supportsAllDrives=true&includeItemsFromAllDrives=true"
        f"&fields=files(id,size,md5Checksum)",
    )
    return [
        {"id": f["id"], "size": int(f.get("size") or 0), "md5": f.get("md5Checksum") or ""}
        for f in data.get("files") or []
    ]


def copied_sizes(files):
    """`{name: size}` of the files directly in the folder; a name twice counts as not copied."""
    seen = {}
    for f in files:
        if f["path"] == f["name"]:
            seen.setdefault(f["name"], []).append(f["size"])
    return {n: s[0] for n, s in seen.items() if len(s) == 1}


def md5_of(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def fetch(url, dest, size, opener=urllib.request.urlopen, sleep=time.sleep):
    """Download to `dest` through `.part`, resuming after a drop; the size must match BEV's."""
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
                            log(f"  {got / 2**30:.1f} of {size / 2**30:.1f} GiB")
        except (OSError, urllib.error.URLError) as exc:
            log(f"  attempt {attempt} broke off: {exc}")
            sleep(min(2**attempt, 60))
    got = os.path.getsize(part) if os.path.exists(part) else 0
    if got != size:
        raise SystemExit(f"::error::{os.path.basename(dest)}: {got} bytes downloaded, BEV says {size}.")
    os.replace(part, dest)
    return size


def verify(found, size, md5):
    """Why the copy on Drive is not the file, or "" when it is."""
    if len(found) != 1:
        return f"Drive holds {len(found)} files of the name, not one"
    if found[0]["size"] != size:
        return f"Drive holds {found[0]['size']} bytes, the file has {size}"
    if found[0]["md5"] != md5:
        return f"Drive's md5 {found[0]['md5'] or '(none)'} is not the file's {md5}"
    return ""


def creds_or_die():
    creds = auth.from_env()
    if creds is None:
        raise SystemExit(
            "::error::No Drive sign-in: set GDRIVE_CREDENTIALS, or DRIVE_CLIENT "
            "with DRIVE_SECRET and DRIVE_REFRESH (Maintenance · Drive sign-in)."
        )
    return creds


def release_folder(creds, parent, release):
    return folder.ensure_folder(creds, folder.folder_id(parent), release)


def access_problem(info):
    """Why the signed-in account can't put tiles into the folder, or "" when it can."""
    if info.get("mimeType") != folder.FOLDER_MIME:
        return f'"{info.get("name", "?")}" is not a folder'
    if info.get("trashed"):
        return f'folder "{info.get("name", "?")}" is in the trash'
    if not (info.get("capabilities") or {}).get("canAddChildren"):
        return f'this account may not add files to folder "{info.get("name", "?")}"; share it as editor'
    return ""


def free_bytes(quota):
    """Free bytes on Drive, or None when the account has no limit."""
    if not quota.get("limit"):
        return None
    return int(quota["limit"]) - int(quota.get("usage") or 0)


def space_problem(free, largest=LARGEST_TILE, total=ALL_TILES):
    """`(level, message)` for the free space, `("", "")` when every file fits."""
    if free is None or free >= total:
        return "", ""
    gb = f"{free / 1e9:.1f} GB free"
    if free < largest:
        return "error", f"{gb} on Drive, the largest file needs {largest / 1e9:.1f} GB"
    return "warning", f"{gb} on Drive, all files need {total / 1e9:.0f} GB; the chain will stop on a full Drive"


def drive_check(folder_ref, largest=LARGEST_TILE, total=ALL_TILES):
    """Exit code of the sign-in, folder and space check, its findings logged."""
    creds = creds_or_die()
    about = auth.api_get(creds, "/drive/v3/about?fields=user(emailAddress),storageQuota(limit,usage)")
    who = (about.get("user") or {}).get("emailAddress") or "?"
    log(f"signed in as {who}")
    fid = folder.folder_id(folder_ref)
    try:
        info = auth.api_get(
            creds,
            f"/drive/v3/files/{fid}?supportsAllDrives=true"
            f"&fields=id,name,mimeType,trashed,capabilities(canAddChildren)",
        )
    except auth.AuthError as exc:
        log(f"::error::{who} can't open Drive folder {fid}: {exc}. Share the folder with {who} as editor.")
        return 1
    why = access_problem(info)
    if why:
        log(f"::error::Drive folder {fid}: {why}.")
        return 1
    log(f'folder "{info.get("name")}" ({fid}) is writable')
    free = free_bytes(about.get("storageQuota") or {})
    level, msg = space_problem(free, largest, total)
    if level:
        log(f"::{level}::{msg}.")
    else:
        log("free space: " + ("no limit" if free is None else f"{free / 1e9:.0f} GB"))
    return 1 if level == "error" else 0


def do_check(args):
    return drive_check(args.folder)


def do_next(args):
    creds = creds_or_die()
    fid = release_folder(creds, args.folder, args.release)
    sizes = {n: remote_size(tile_url(args.release, n)) for n in TILES}
    name, left = pick(sizes, copied_sizes(folder.listing(creds, fid)[0]))
    lines = next_outputs(name, sizes[name] if name else 0, left, sum(sizes.values()))
    for line in lines:
        log(line)
    if args.output:
        # helpers print their own news to stdout, which GitHub refuses among a step's outputs
        with open(args.output, "a", encoding="utf-8") as f:
            f.write("".join(line + "\n" for line in lines))
    return 0


def next_outputs(name, size, left, total):
    """The `key=value` lines `--next` hands the workflow."""
    return [f"tile={name}", f"size={size}", f"left={left}", f"total_gb={total / 1e9:.1f}"]


def do_fetch(args):
    name = known_or_die(args.tile)
    url = tile_url(args.release, name)
    size = remote_size(url)
    t0 = time.time()
    fetch(url, os.path.join(args.out, name), size)
    el = max(time.time() - t0, 1e-6)
    log(f"{name}: {size / 2**30:.2f} GiB in {el:.0f} s ({size / el / 1e6:.1f} MB/s)")
    return 0


def do_put(args):
    name = known_or_die(args.tile)
    creds = creds_or_die()
    fid = release_folder(creds, args.folder, args.release)
    size, md5 = os.path.getsize(args.file), md5_of(args.file)
    t0 = time.time()
    folder.upload_clobber(creds, args.file, name, fid, f"BEV ALS DTM 1 m, release {args.release}, CC BY 4.0")
    el = max(time.time() - t0, 1e-6)
    log(f"uploaded {name}: {size / 2**30:.2f} GiB in {el:.0f} s ({size / el / 1e6:.1f} MB/s)")
    why = verify(on_drive(creds, fid, name), size, md5)
    if why:
        log(f"::error::{name}: {why}.")
        return 1
    log(f"{name} on Drive: {size} bytes, md5 {md5} ✓")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--check", action="store_true", help="check sign-in, folder access and space")
    what.add_argument("--next", action="store_true", help="print the next tile to copy")
    what.add_argument("--fetch", action="store_true", help="download one tile from BEV")
    what.add_argument("--put", action="store_true", help="upload one tile and check it")
    ap.add_argument("--release", default=RELEASE, help="BEV's mosaic date, YYYYMMDD")
    ap.add_argument("--folder", default="", help="the Drive folder, a link or an id")
    ap.add_argument("--tile", default="")
    ap.add_argument("--file", default="")
    ap.add_argument("--out", default="dl")
    ap.add_argument("--output", default="", help="with --next, the file its key=value lines go to")
    args = ap.parse_args(argv)
    if args.check:
        return do_check(args)
    if args.next:
        return do_next(args)
    if args.fetch:
        return do_fetch(args)
    return do_put(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (auth.AuthError, RuntimeError) as exc:
        print(f"::error::{exc}")
        sys.exit(1)
