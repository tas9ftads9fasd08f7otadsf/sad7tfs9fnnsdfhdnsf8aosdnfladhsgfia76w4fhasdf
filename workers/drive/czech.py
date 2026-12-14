#!/usr/bin/env python3
"""ČÚZK's LiDAR terrain of Czechia (DMR 5G, then DMR 4G) copied to a Drive folder a batch of sheets at a time.

python3 workers/drive/czech.py --check --root=<id>
python3 workers/drive/czech.py --next --root=<id> --product=DMR5G --batch=500 --batch-file=b.txt
python3 workers/drive/czech.py --copy --root=<id> --product=DMR5G --batch-file=b.txt
"""

import argparse
import importlib.util
import os
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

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
austria = load("drive_austria", "austria.py")

# copied in this order; the chain ends after the last
PRODUCTS = ("DMR5G", "DMR4G")
COUNTRY_FOLDER = "Czech"

# measured on 120 random sheets in December 2026: DMR 5G 1.8 MB a sheet, DMR 4G 0.1 MB
LARGEST_SHEET = 100_000_000
ALL_SHEETS = 45_000_000_000

# a feed with fewer sheets is broken, not a smaller country (20 308 sheets in 2026)
MIN_SHEETS = 15_000
JOBS = 8


def log(msg):
    print(msg, flush=True)


def feed_url(product):
    return f"https://atom.cuzk.gov.cz/{product}-ETRS89/{product}-ETRS89.xml"


def sheet_url(product, sheet):
    return f"https://openzu.cuzk.gov.cz/opendata/{product}/epsg-3045/{sheet}.zip"


def product_or_die(product):
    if product in PRODUCTS:
        return product
    raise SystemExit(f'::error::"{product}" is none of {", ".join(PRODUCTS)}.')


def next_product(product):
    """The product the chain copies after `product`, or "" after the last."""
    i = PRODUCTS.index(product)
    return PRODUCTS[i + 1] if i + 1 < len(PRODUCTS) else ""


def sheets_in(feed, product):
    """The map sheets a product's ATOM feed lists, sorted; a short list is an error."""
    found = sorted(set(re.findall(rf"CUZK_{product}-ETRS89_(\d+_\d+)\.xml", feed)))
    if len(found) < MIN_SHEETS:
        raise SystemExit(
            f"::error::ČÚZK's {product} feed lists {len(found)} sheets, expecting over {MIN_SHEETS}. "
            f"Is {feed_url(product)} whole?"
        )
    return found


def read_feed(product, opener=urllib.request.urlopen, sleep=time.sleep):
    """The feed's text; it is 30 MB and ČÚZK is slow, so a dropped read is retried."""
    for attempt in range(1, austria.TRIES + 1):
        try:
            with opener(urllib.request.Request(feed_url(product)), timeout=300) as resp:
                return resp.read().decode("utf-8")
        except OSError as exc:
            log(f"  feed read {attempt} broke off: {exc}")
            sleep(min(2**attempt, 60))
    raise SystemExit(f"::error::ČÚZK's {product} feed could not be read in {austria.TRIES} attempts.")


def zip_name(sheet):
    return f"{sheet}.zip"


def pick_batch(sheets, present, size):
    """The next `size` sheets Drive lacks, and how many it lacks in all."""
    missing = [s for s in sheets if zip_name(s) not in present]
    return missing[:size], len(missing)


def then_after(product, count, left):
    """The product the next run copies: this one while sheets remain after the batch."""
    return product if left > count else next_product(product)


def batch_outputs(product, count, left, then):
    """The `key=value` lines `--next` hands the workflow."""
    return [f"product={product}", f"count={count}", f"left={left}", f"then={then}"]


def product_folder(creds, root, country, product):
    return folder.ensure_path(creds, folder.folder_id(root), [country, product])


def drive_copies(files):
    """`{name: [{size, md5}]}` of the files directly in the folder."""
    out = {}
    for f in files:
        if f["path"] == f["name"]:
            out.setdefault(f["name"], []).append(
                {"size": f["size"], "md5": (f.get("raw") or {}).get("md5Checksum") or ""}
            )
    return out


def failures(sent, copies):
    """`name: why` for each sent file whose copy on Drive is not it."""
    out = []
    for name, size, md5 in sent:
        why = austria.verify(copies.get(name, []), size, md5)
        if why:
            out.append(f"{name}: {why}")
    return out


def download(product, sheet, out):
    url = sheet_url(product, sheet)
    path = os.path.join(out, zip_name(sheet))
    austria.fetch(url, path, austria.remote_size(url))
    return path


def do_check(args):
    return austria.drive_check(args.root, LARGEST_SHEET, ALL_SHEETS)


def do_next(args):
    product = product_or_die(args.product)
    creds = austria.creds_or_die()
    fid = product_folder(creds, args.root, args.country_folder, product)
    sheets = sheets_in(read_feed(product), product)
    present = set(austria.copied_sizes(folder.listing(creds, fid)[0]))
    batch, left = pick_batch(sheets, present, args.batch)
    log(f"{product}: {len(sheets)} sheets, {left} not on Drive, this run copies {len(batch)}")
    with open(args.batch_file, "w", encoding="utf-8") as f:
        f.write("".join(s + "\n" for s in batch))
    lines = batch_outputs(product, len(batch), left, then_after(product, len(batch), left))
    for line in lines:
        log(line)
    if args.output:
        # helpers print their own news to stdout, which GitHub refuses among a step's outputs
        with open(args.output, "a", encoding="utf-8") as f:
            f.write("".join(line + "\n" for line in lines))
    return 0


def do_copy(args):
    product = product_or_die(args.product)
    creds = austria.creds_or_die()
    fid = product_folder(creds, args.root, args.country_folder, product)
    with open(args.batch_file, encoding="utf-8") as f:
        batch = [line.strip() for line in f if line.strip()]
    t0, sent = time.time(), []
    # downloads run ahead in threads; uploads stay in this one, sharing the token
    with ThreadPoolExecutor(JOBS) as pool:
        for i, path in enumerate(pool.map(lambda s: download(product, s, args.out), batch), 1):
            name = os.path.basename(path)
            size, md5 = os.path.getsize(path), austria.md5_of(path)
            folder.upload(creds, path, name, fid, f"ČÚZK {product}, sheet {name[:-4]}, free to use")
            os.remove(path)
            sent.append((name, size, md5))
            if i % 50 == 0 or i == len(batch):
                log(f"  {i}/{len(batch)} sheets on Drive, {time.time() - t0:.0f} s")
    bad = failures(sent, drive_copies(folder.listing(creds, fid, extra="md5Checksum")[0]))
    for line in bad:
        log(f"::error::{line}.")
    if bad:
        return 1
    log(f"{len(sent)} sheets of {product} on Drive, each checked by size and md5 ✓")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--check", action="store_true", help="check sign-in, root folder access and space")
    what.add_argument("--next", action="store_true", help="pick the next batch of sheets")
    what.add_argument("--copy", action="store_true", help="copy the batch to Drive and check it there")
    ap.add_argument("--root", default="", help="the Drive root folder, a link or an id")
    ap.add_argument("--country-folder", default=COUNTRY_FOLDER, help="the subfolder of the root for Czechia")
    ap.add_argument("--product", default=PRODUCTS[0])
    ap.add_argument("--batch", type=int, default=500, help="sheets a run")
    ap.add_argument("--batch-file", default="batch.txt")
    ap.add_argument("--output", default="", help="with --next, the file its key=value lines go to")
    ap.add_argument("--out", default="dl")
    args = ap.parse_args(argv)
    if args.batch < 1:
        raise SystemExit("::error::--batch must be at least 1.")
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
