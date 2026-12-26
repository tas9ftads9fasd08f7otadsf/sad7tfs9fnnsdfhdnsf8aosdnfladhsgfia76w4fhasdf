#!/usr/bin/env python3
"""A country's rocks, joined from the packages its regions published.

python3 workers/contours-rocks/join-rocks.py --region=slovensko --out=contours-out
"""

import argparse
import gzip
import heapq
import importlib.util
import itertools
import json
import os
import sys
import tempfile
import zipfile

_HERE = os.path.dirname(os.path.abspath(__file__))
_WORKERS = os.path.dirname(_HERE)
sys.path.insert(0, os.path.join(_WORKERS, "lib"))
import map_settings  # noqa: E402
import region_rocks  # noqa: E402


def _load(name, path):
    """workers/*.py can't be imported normally because of the dash in their names."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, os.path.join(_WORKERS, path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def polygons(feature):
    """A feature's area as a valid shape, or None when nothing of it is left."""
    from shapely import make_valid
    from shapely.geometry import shape

    geom = make_valid(shape(feature["geometry"]))
    return _load("clip_tiles", "lib/clip-tiles.py")._same_kind(geom, "Polygon")


def joined_features(sides):
    """The features of one tile, `sides` a list per region: what overlaps across a border is one shape."""
    from shapely import unary_union
    from shapely.strtree import STRtree

    every = [(side, f, polygons(f)) for side, features in enumerate(sides) for f in features]
    every = [(side, f, g) for side, f, g in every if g is not None and not g.is_empty]
    group = list(range(len(every)))

    def root(i):
        while group[i] != i:
            group[i] = group[group[i]]
            i = group[i]
        return i

    tree = STRtree([g for *_, g in every])
    for i, (side, _, geom) in enumerate(every):
        for j in tree.query(geom, predicate="intersects"):
            if every[j][0] != side:
                group[root(int(j))] = root(i)
    pieces = {}
    for i, item in enumerate(every):
        pieces.setdefault(root(i), []).append(item)
    out = []
    for parts in pieces.values():
        # the larger piece knows the rock better
        best = max(parts, key=lambda p: (p[1]["properties"].get("area") or 0, p[2].area))[1]
        geometry = best["geometry"] if len(parts) == 1 else unary_union([g for *_, g in parts])
        out.append({"geometry": geometry, "properties": best["properties"]})
    return out


def joined_tile(tiles):
    """One tile from the same tile of several regions, uncompressed."""
    import mapbox_vector_tile

    sides, extent = {}, 4096
    for n, raw in enumerate(tiles):
        for name, layer in mapbox_vector_tile.decode(raw, default_options={"y_coord_down": True}).items():
            extent = layer.get("extent", extent)
            sides.setdefault(name, [[] for _ in tiles])[n] = layer["features"]
    return mapbox_vector_tile.encode(
        [{"name": name, "features": joined_features(s)} for name, s in sides.items()],
        default_options={"extents": extent, "y_coord_down": True},
    )


def join(paths, out):
    """Join the archives into `out`; returns `(tiles, tiles joined at a border, maxzoom)`."""
    from pmtiles.reader import MmapSource, Reader, all_tiles
    from pmtiles.tile import Compression, zxy_to_tileid
    from pmtiles.writer import Writer

    readers = []
    for path in paths:
        with open(path, "rb") as f:
            readers.append(Reader(MmapSource(f)))
    headers = [r.header() for r in readers]
    # one maxzoom an archive: past it the map overzooms, so a shallower region would leave a hole
    top = min(h["max_zoom"] for h in headers)

    def stream(n):
        for (z, x, y), data in all_tiles(readers[n].get_bytes):
            if z <= top:
                yield zxy_to_tileid(z, x, y), n, data

    def plain(n, data):
        return gzip.decompress(data) if headers[n]["tile_compression"] == Compression.GZIP else data

    tiles = seams = 0
    with open(out, "wb") as f:
        writer = Writer(f)
        # every archive is in tile order, so one pass over all of them holds one tile at a time
        in_order = heapq.merge(*map(stream, range(len(readers))), key=lambda t: t[:2])
        for tile_id, group in itertools.groupby(in_order, key=lambda t: t[0]):
            owners = [(n, data) for _, n, data in group]
            n, data = owners[0]
            if len(owners) > 1 or headers[n]["tile_compression"] != Compression.GZIP:
                raw = plain(n, data) if len(owners) == 1 else joined_tile([plain(*o) for o in owners])
                # mtime=0, or equal tiles hash apart and lose deduplication
                data = gzip.compress(raw, 9, mtime=0)
            tiles += 1
            seams += len(owners) > 1
            writer.write_tile(tile_id, data)
        header = dict(headers[0], tile_compression=Compression.GZIP)
        for key, pick in (("min_lon_e7", min), ("min_lat_e7", min), ("max_lon_e7", max), ("max_lat_e7", max)):
            header[key] = pick(h[key] for h in headers)
        header["center_lon_e7"] = (header["min_lon_e7"] + header["max_lon_e7"]) // 2
        header["center_lat_e7"] = (header["min_lat_e7"] + header["max_lat_e7"]) // 2
        header["center_zoom"] = min(h["min_zoom"] for h in headers)
        writer.finalize(header, readers[0].metadata())
    return tiles, seams, top


def download(items, folder_path):
    """The rocks of each region, unpacked from its package on Drive; returns the paths."""
    drive = _load("drive_folder", "drive/folder.py")
    pool = drive.drive.Pool(creds=drive.auth.from_env())
    out = []
    for key, item in items.items():
        archive = os.path.join(folder_path, f"{key}.zip")
        drive.fetch(pool, item, archive, drive.Progress(item["size"]))
        out.append(unpack(archive, key, folder_path))
        os.remove(archive)
    return out


def unpack(archive, key, folder_path):
    """The one rocks archive of a region's package."""
    path = os.path.join(folder_path, f"{key}.pmtiles")
    with zipfile.ZipFile(archive) as z:
        names = [n for n in z.namelist() if n.endswith(region_rocks.SUFFIX)]
        if len(names) != 1:
            raise SystemExit(f"::error::The rocks package of {key} holds {len(names)} files *{region_rocks.SUFFIX}.")
        with z.open(names[0]) as src, open(path, "wb") as dst:
            while block := src.read(1 << 20):
                dst.write(block)
    return path


def write_facts(out, top, facts):
    """What `site.sh` reads of a rocks build, taken over from the regions."""
    for name, value in (
        ("rock-maxzoom.txt", top),
        ("rock-slope.txt", facts["slope"]),
        ("rock-source.txt", facts["source"]),
        ("dem-source.txt", facts["source"]),
    ):
        with open(os.path.join(out, name), "w", encoding="utf-8") as f:
            f.write(f"{value}\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--region", required=True)
    ap.add_argument("--maps", default=region_rocks.CATALOG)
    ap.add_argument("--out", default="contours-out")
    args = ap.parse_args()

    regions = map_settings.regions()
    with open(args.maps, encoding="utf-8") as f:
        found, missing = region_rocks.published(json.load(f), regions, args.region)
    if missing or not found:
        print(f"::error::No published rocks for {', '.join(missing) or args.region}.", file=sys.stderr)
        return 1
    os.makedirs(args.out, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        paths = download(found, tmp)
        tiles, seams, top = join(paths, os.path.join(args.out, "rocks.pmtiles"))
    write_facts(args.out, top, region_rocks.facts(found))
    print(f"Rocks of {len(found)} regions joined: {tiles} tiles to z{top}, {seams} of them on a border.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
