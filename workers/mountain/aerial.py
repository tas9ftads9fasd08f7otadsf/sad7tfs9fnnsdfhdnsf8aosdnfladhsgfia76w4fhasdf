#!/usr/bin/env python3
"""A mountain's aerial photos: XYZ JPEG tiles over its box → one raster `.pmtiles`, cut to its outline.

    python3 workers/mountain/aerial.py --season=summer --source=ofmozaika_sk \
        --bbox=19.9,49.09,20.32,49.25 --poly=data/region.geojson --out=_site/tiles/vysoke_tatry-aerial_summer.pmtiles
"""

import argparse
import importlib.util
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_WORKERS = os.path.dirname(_HERE)


def _load(name, path):
    """By path: `workers/dem/tiles.py` is another `tiles` module."""
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_tiles = _load("shading_tiles", os.path.join(_WORKERS, "rocks-shading", "tiles.py"))
Fetcher, tile_range, lonlat_to_tile = _tiles.Fetcher, _tiles.tile_range, _tiles.lonlat_to_tile
_mask = _load("region_mask", os.path.join(_WORKERS, "lib", "region-mask.py"))
_settings = _load("map_settings", os.path.join(_WORKERS, "lib", "map_settings.py"))
_drive = _load("aerial_drive", os.path.join(_HERE, "aerial-drive.py"))


def source(key, season, path=None):
    """A photo source of `sources.aerial`; `{}` for none."""
    if not key:
        return {}
    path = path or _settings.PATH
    known = _settings.aerial_sources(path)
    if key not in known:
        raise SystemExit(f"::error::Unknown aerial source “{key}” – {path} has {', '.join(known)}.")
    if known[key].get("season") != season:
        raise SystemExit(f"::error::Aerial source “{key}” is for {known[key].get('season')}, not {season}.")
    return known[key]


def wanted(bbox, minzoom, maxzoom):
    """Every tile over the box, shallow zooms first."""
    out = []
    for z in range(minzoom, maxzoom + 1):
        x0, y0, x1, y1 = tile_range(bbox, z)
        out += [(z, x, y) for x in range(x0, x1) for y in range(y0, y1)]
    return out


def window(bbox, z, x, y, size):
    """The box's pixels in the tile, or None when the tile lies wholly inside it."""
    w, s, e, n = bbox
    left, top = lonlat_to_tile(w, n, z)
    right, bottom = lonlat_to_tile(e, s, z)
    px = [round(min(max((v - o) * size, 0), size)) for v, o in ((left, x), (top, y), (right, x), (bottom, y))]
    return None if px == [0, 0, size, size] else tuple(px)


def outline_mask(rings, z, x, y, size):
    """The outline's pixels in the tile: 255 inside, 0 beyond, holes clear."""
    from PIL import Image, ImageDraw  # noqa: PLC0415

    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    for ring, hole in sorted(rings, key=lambda r: r[1]):
        points = [((tx - x) * size, (ty - y) * size) for tx, ty in (lonlat_to_tile(lon, lat, z) for lon, lat in ring)]
        draw.polygon(points, fill=0 if hole else 255)
    return mask


def cut(path, bbox, z, x, y, rings=None):
    """A tile crossing the edge, as a WebP clear beyond it; inside, the JPEG; beyond, None."""
    from PIL import Image, ImageDraw  # noqa: PLC0415

    with Image.open(path) as img:
        if rings:
            mask = outline_mask(rings, z, x, y, img.width)
            low, high = mask.getextrema()
            if high == 0:
                return None
            if low == 255:
                return path
        else:
            box = window(bbox, z, x, y, img.width)
            if box is None:
                return path
            mask = Image.new("L", img.size, 0)
            if box[2] > box[0] and box[3] > box[1]:
                ImageDraw.Draw(mask).rectangle((box[0], box[1], box[2] - 1, box[3] - 1), fill=255)
        clear = img.convert("RGBA")
    clear.putalpha(mask)
    out = path + ".cut.webp"
    clear.save(out, "WEBP", quality=85)
    return out


def needed(bbox, z, x, y, rings=None):
    """Whether the package shows any of the tile: inside the outline, else the box."""
    if rings:
        return outline_mask(rings, z, x, y, 16).getextrema()[1] > 0
    box = window(bbox, z, x, y, 16)
    return box is None or (box[2] > box[0] and box[3] > box[1])


def ask_again(fetcher, z, x0, y0, x1, y1, keep):
    """383: a 404 cached as an empty marker is asked again where the package needs it."""
    count = 0
    for x in range(x0, x1):
        for y in range(y0, y1):
            path = fetcher.path(z, x, y)
            if os.path.isfile(path) and os.path.getsize(path) == 0 and keep(z, x, y):
                os.remove(path)
                count += 1
    return count


def from_parent(fetcher, z, x, y, minzoom):
    """383: a tile the server lacks, cut from the nearest parent it has and enlarged."""
    from PIL import Image  # noqa: PLC0415

    for up in range(1, z - minzoom + 1):
        parent = fetcher.path(z - up, x >> up, y >> up)
        if not (os.path.isfile(parent) and os.path.getsize(parent) > 0):
            continue
        scale = 1 << up
        with Image.open(parent) as img:
            side = img.width // scale
            left, top = (x % scale) * side, (y % scale) * side
            part = img.convert("RGB").crop((left, top, left + side, top + side))
            out = fetcher.path(z, x, y) + ".fill.jpg"
            os.makedirs(os.path.dirname(out), exist_ok=True)
            part.resize((img.width, img.height), Image.Resampling.BICUBIC).save(out, "JPEG", quality=85)
        return out
    return None


def as_webp(path, quality=80):
    """A tile as WebP: a third smaller than JPEG at the same look; a cut tile already is one."""
    if path.endswith(".webp"):
        return path
    from PIL import Image  # noqa: PLC0415

    out = path + ".webp"
    if not (os.path.isfile(out) and os.path.getmtime(out) >= os.path.getmtime(path)):
        with Image.open(path) as img:
            img.convert("RGB").save(out, "WEBP", quality=quality, method=4)
    return out


# xuastc 6 × 6: about a jpeg's size and look, a ninth of rgba on the gpu
KTX2_FLAGS = ["-ktx2", "-ldr_6x6i"]


def as_ktx2(path):
    """A tile as KTX2 (XUASTC 6 × 6), which the GPU keeps as ASTC."""
    import subprocess  # noqa: PLC0415
    import tempfile  # noqa: PLC0415

    out = path + ".ktx2"
    if os.path.isfile(out) and os.path.getmtime(out) >= os.path.getmtime(path):
        return out
    with tempfile.TemporaryDirectory() as tmp:
        src = path
        if not path.endswith(".png"):
            # basisu reads no WebP, and a PNG keeps a cut tile's clear edge
            from PIL import Image  # noqa: PLC0415

            src = os.path.join(tmp, "tile.png")
            with Image.open(path) as img:
                img.save(src, "PNG")
        subprocess.run(
            ["basisu", *KTX2_FLAGS, "-no_multithreading", "-file", src, "-output_file", out],
            check=True,
            stdout=subprocess.DEVNULL,
        )
    return out


def zoom(value, default):
    """A zoom as the form takes it, `18` or `z18`."""
    return int(str(value).strip().lstrip("zZ") or default)


def e7(value):
    return int(round(value * 1e7))


TILE_TYPES = {"jpeg": ("JPEG", "jpg"), "webp": ("WEBP", "webp"), "ktx2": ("UNKNOWN", "ktx2")}


def write(out, tiles, bbox, minzoom, maxzoom, name, fmt="jpeg"):
    """`tiles` maps (z, x, y) to an image on disk; the archive says what it holds."""
    from pmtiles.tile import Compression, TileType, zxy_to_tileid  # noqa: PLC0415
    from pmtiles.writer import Writer  # noqa: PLC0415

    tile_type, format_name = TILE_TYPES[fmt]
    w, s, e, n = bbox
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "wb") as f:
        writer = Writer(f)
        for zxy in sorted(tiles, key=lambda t: zxy_to_tileid(*t)):
            with open(tiles[zxy], "rb") as jpeg:
                writer.write_tile(zxy_to_tileid(*zxy), jpeg.read())
        writer.finalize(
            {
                "tile_type": TileType[tile_type],
                "tile_compression": Compression.NONE,
                "min_zoom": minzoom,
                "max_zoom": maxzoom,
                "min_lon_e7": e7(w),
                "min_lat_e7": e7(s),
                "max_lon_e7": e7(e),
                "max_lat_e7": e7(n),
                "center_zoom": min(maxzoom, minzoom + 4),
                "center_lon_e7": e7((w + e) / 2),
                "center_lat_e7": e7((s + n) / 2),
            },
            {
                "name": name,
                "format": format_name,
                "type": "baselayer",
                "description": "Aerial photos (orthophoto mosaic)",
            },
        )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--season", required=True)
    ap.add_argument("--source", default="", help="key of `sources.aerial`; empty = no photos")
    ap.add_argument("--bbox", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cache", default="aerial-cache")
    ap.add_argument("--poly", default="", help="the range's outline (GeoJSON); else its box")
    ap.add_argument("--url", default="", help="instead of the source's own")
    ap.add_argument("--maxzoom", default="", help="instead of the source's own")
    ap.add_argument("--format", default="jpeg", choices=tuple(TILE_TYPES), help="tiles in the archive")
    # a volunteer server: few connections, and the cache spares it the next run
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--on-drive", action="store_true", help="only say by the exit code whether it reads Drive")
    ap.add_argument("--github-output", default=os.environ.get("GITHUB_OUTPUT", ""))
    args = ap.parse_args()

    conf = source(args.source, args.season)
    url = args.url or conf.get("url") or ""
    on_drive = bool(conf.get("drive")) and not args.url
    if args.on_drive:
        return 0 if on_drive else 1
    out = {"enabled": "false"}
    if url or on_drive:
        bbox = [float(v) for v in args.bbox.split(",")]
        minzoom = int(conf.get("minzoom", 8))
        maxzoom = zoom(args.maxzoom, conf.get("maxzoom", 17))
        fetcher = Fetcher(url, os.path.join(args.cache, args.season), jobs=args.jobs, ua="project")
        rings = _mask.rings_from_geojson(args.poly) if args.poly and os.path.isfile(args.poly) else None
        if args.poly and not rings:
            print(f"::warning::No outline at {args.poly} – the photos are cut to the box.")
        tiles = {}

        def keep(z, x, y):
            return needed(bbox, z, x, y, rings)

        if on_drive:
            needs = [t for t in wanted(bbox, minzoom, maxzoom) if keep(*t)]
            _drive.render(conf, bbox, minzoom, maxzoom, fetcher.cache, needs, rings, tile_range)
        else:
            for z in range(minzoom, maxzoom + 1):
                x0, y0, x1, y1 = tile_range(bbox, z)
                again = ask_again(fetcher, z, x0, y0, x1, y1, keep)
                print(f"z{z}: {(x1 - x0) * (y1 - y0)} tiles, {again} asked again", flush=True)
                fetcher.fetch_all(z, x0, y0, x1, y1)
        filled, holes = 0, []
        for z, x, y in wanted(bbox, minzoom, maxzoom):
            path = fetcher.path(z, x, y)
            if not (os.path.isfile(path) and os.path.getsize(path) > 0):
                if not keep(z, x, y):
                    continue
                path = from_parent(fetcher, z, x, y, minzoom)
                if not path:
                    holes.append((z, x, y))
                    continue
                filled += 1
            kept = cut(path, bbox, z, x, y, rings)
            if kept:
                converted = {"webp": as_webp, "ktx2": as_ktx2}.get(args.format)
                tiles[(z, x, y)] = converted(kept) if converted else kept
        if filled:
            print(f"::warning::{filled} {args.season} tiles the server lacks are their parent, enlarged.")
        if holes:
            raise SystemExit(
                f"::error::{len(holes)} {args.season} tiles have no photo and no parent "
                f"to stand in, e.g. {holes[:3]} – a package with holes isn't published."
            )
        if fetcher.n_fail > len(tiles) * 0.02:
            raise SystemExit(
                f"::error::{fetcher.n_fail} {args.season} tiles failed – "
                f"a package with holes isn't published. Run it again; "
                f"the cache keeps what came."
            )
        if tiles:
            name = os.path.basename(args.out).removesuffix(".pmtiles")
            write(args.out, tiles, bbox, minzoom, maxzoom, name, fmt=args.format)
            size = os.path.getsize(args.out)
            print(f"{args.out}: {len(tiles)} tiles, z{minzoom}–z{maxzoom}, {size / 1048576:.0f} MB")
            out = {"enabled": "true", "maxzoom": str(maxzoom)}
        else:
            print(f"::warning::{url or args.source} gave no tile over {args.bbox} – no {args.season} photos.")
    else:
        print(
            f"::notice::No {args.season} aerial photos: the range's `aerial_{args.season}` "
            f"in config/map-settings.json is empty."
        )
    if args.github_output:
        with open(args.github_output, "a") as f:
            f.write("".join(f"{k}={v}\n" for k, v in out.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
