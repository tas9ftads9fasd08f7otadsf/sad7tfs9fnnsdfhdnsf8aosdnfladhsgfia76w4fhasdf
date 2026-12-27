#!/usr/bin/env python3
"""The map catalog `maps.json` – what is written into it and where."""

import importlib.util
import json
import os
import re
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_WORKERS = os.path.dirname(_HERE)
_DATA = os.path.join(os.path.dirname(_WORKERS), "config")
sys.path.insert(0, os.path.join(_WORKERS, "lib"))
import map_settings  # noqa: E402
import range_outlines  # noqa: E402

_DRIVE = os.path.join(_WORKERS, "drive")


def _load(name, path):
    """workers/*.py can't be imported normally because of the dash in their names."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


folder = _load("drive_folder", os.path.join(_DRIVE, "folder.py"))
packages = _load("deploy_packages", os.path.join(_HERE, "packages.py"))
names = _load("deploy_names", os.path.join(_HERE, "names.py"))


def env(name, default=""):
    return (os.environ.get(name) or default).strip()


def log(msg):
    print(msg, flush=True)


TEST_KEY = re.compile(r"(.+)[_-]test(\d+(?:[.-]\d+)?)km2")


def split_test(key):
    """`presovsky_test4km2` → (`presovsky`, `4`), a range's `pieniny-test0-5km2` → (`pieniny`, `0.5`)."""
    found = TEST_KEY.fullmatch(key)
    return (found[1], found[2].replace("-", ".")) if found else (key, "")


CATALOG = "maps.json"
CATALOG_TEST = "maps-test.json"

# former part keys of the base map
LEGACY_PARTS = {"trasy": "trails", "navigacia": "routing", "znacky": "signs"}


def catalog_file(base=CATALOG):
    """`maps.json`, or `maps-test.json` for a test. Empty = don't write."""
    if not base:
        return ""
    test_km2 = env("TEST_KM2", "0")
    if test_km2 in ("", "0"):
        return base
    head, _, ext = base.rpartition(".")
    stem = head or base
    # the answer travels on, so `-test` must not be added twice
    if stem.endswith("-test"):
        return base
    return f"{stem}-test" + (f".{ext}" if head else "")


def write_base(path):
    """Where a run keeps the catalog as it found it – `catalog.sh` merges from it."""
    return f"{path}.base"


def node_at(data, cat):
    """The catalog's node at `cat` as `catalog_path` names it, or {} – read, never made."""
    if len(cat) > 1 and cat[0] == names.MOUNTAINS:
        return ((data.get(names.MOUNTAINS) or {}).get(names.RANGES) or {}).get(cat[1]) or {}
    node = data.get(cat[0]) or {}
    if len(cat) > 1:
        node = (node.get("regions") or {}).get(cat[1]) or {}
    if len(cat) > 2:
        node = (node.get("subregions") or {}).get(cat[2]) or {}
    return node


def region_entry(man):
    """The region's entry in `manifest.json` – zooms, bbox, height sources."""
    key = man.get("default_region")
    return ((man.get("regions") or {}).get(key) or {}) if key else {}


TILE_LAYERS = (
    "pmtiles",
    "terrain_advanced",
    "contours",
    "rocks",
    "trails",
    "features",
    "points",
    "transport",
    "paths",
    "boundaries",
    "water",
    "rail",
    "rail_routing",
    "history",
    "names",
    "ski",
    "buildings",
    "aerial_summer",
    "aerial_winter",
    "orthophoto",
    "omt_landscape",
    "omt_points",
    "omt_roads",
    "omt_paths",
    "omt_railways",
    "omt_water",
    "omt_boundaries",
    "omt_settlements",
)


def tiles_paths(man, reg):
    """Paths to `.pmtiles` in the package, from the manifest – a key can't tell them."""
    out = {k: reg[k] for k in TILE_LAYERS if reg.get(k)}
    dem = (man.get("dem") or "").rstrip("/")
    if dem.endswith(".pmtiles"):
        out["terrain"] = "tiles/" + dem.rsplit("/", 1)[-1]
    return out


def registry_name(regions, key, kind):
    """The registry's name for a key, or None when it has none."""
    key, test = split_test(key)
    tail = f" – quick test {test} km²" if test else ""
    if kind in ("area", "mountain"):
        try:
            if kind == "mountain":
                key = (map_settings.mountains().get(key) or {}).get("area") or key
            name = (map_settings.areas().get(key) or {}).get("name")
        except (OSError, ValueError):
            name = None
    else:
        name = (regions.get(key) or {}).get("name")
    return name + tail if name else None


def catalog_name(regions, key, kind):
    """Human name of a region/area/country – from the registries, never made up."""
    base, test = split_test(key)
    return registry_name(regions, key, kind) or base + (f" – quick test {test} km²" if test else "")


def name_node(node, regions, key, kind):
    """A rename in the registry reaches the catalog; an unknown key keeps its name."""
    name = registry_name(regions, key, kind)
    if name:
        node["name"] = name
    else:
        node.setdefault("name", catalog_name(regions, key, kind))


def now():
    """Unix seconds, the only date format of the catalog."""
    return int(time.time())


def region_models(man, reg):
    """Which source each layer of the region comes from – height models and photos.

    A layer rebuilt alone has no manifest, only the run's environment.
    """
    return {
        "contours": reg.get("dem_source") or env("CONTOURS_SOURCE"),
        "rocks": reg.get("rock_source") or env("ROCKS_SOURCE"),
        "shading": man.get("dem_source") or env("TERRAIN_SOURCE"),
        "abroad": env("TERRAIN_ABROAD_SOURCE"),
        "aerial_summer": reg.get("aerial_summer_source"),
        "aerial_winter": reg.get("aerial_winter_source"),
    }


def migrate_node(maps):
    """Rename former package and part keys of one `maps` entry to today's, in place."""
    for old, new in packages.legacy().items():
        if old in maps:
            entry = maps.pop(old)
            maps.setdefault(new, entry)
    for entry in maps.values():
        if not isinstance(entry, dict):
            continue
        if "popis" in entry:
            entry.setdefault("description", entry.pop("popis"))
        parts = entry.pop("casti", None)
        if isinstance(parts, dict):
            entry.setdefault("parts", parts)
        for key in list((entry.get("parts") or {})):
            part = entry["parts"][key]
            if isinstance(part, dict) and "popis" in part:
                part.setdefault("description", part.pop("popis"))
            if key in LEGACY_PARTS:
                entry["parts"].setdefault(LEGACY_PARTS[key], entry["parts"].pop(key))


# nodes nested in a node; ranges sit in the mountains category, not in a country
NESTS = ("regions", "subregions", names.RANGES)
MOUNTAINS_NAME = "Mountains"


def node_id(regions, key, parent="", listed=True):
    """A node's id, unique across the catalog; `listed` = its key may be in `regions` of the settings."""
    base, test = split_test(key)
    own = (regions.get(base) or {}).get("id") if listed else None
    if not own:
        osmfr = (regions.get(base) or {}).get("osmfr") if listed else None
        own = (
            names.osmfr_id(f"{osmfr['dir']}/{osmfr['slugs'][0]}")
            if osmfr
            else (f"{parent}-" if parent else "") + names.id_piece(base)
        )
    return own + (f"_test{names.id_piece(test)}km2" if test else "")


def stamp_ids(data, regions):
    """Every country, region and subregion carries its id; derived, so rewritten each time."""
    pending = [(v, k, "", True) for k, v in data.items() if not k.startswith(("_", "$")) and isinstance(v, dict)]
    while pending:
        node, key, parent, listed = pending.pop()
        node["id"] = node_id(regions, key, parent, listed)
        for nest in NESTS:
            pending += [
                (v, k, node["id"], nest == "regions") for k, v in (node.get(nest) or {}).items() if isinstance(v, dict)
            ]
    return data


def move_mountains(data):
    """Ranges once sat under their country; they are a category of their own now."""
    for key, country in list(data.items()):
        if key.startswith("_") or key == names.MOUNTAINS or not isinstance(country, dict):
            continue
        for slug, mountain in (country.pop(names.MOUNTAINS, None) or {}).items():
            mountain.setdefault("country", key)
            category = data.setdefault(names.MOUNTAINS, {"name": MOUNTAINS_NAME})
            category.setdefault(names.RANGES, {}).setdefault(slug, mountain)


def name_mountain_countries(category, countries):
    """The countries the category's ranges lie in, so an app can group them."""
    used = {n.get("country") for n in (category.get(names.RANGES) or {}).values()}
    category["countries"] = {k: dict(v) for k, v in countries.items() if k in used}


def retire_ranges(ranges, known, building):
    """Drop the ranges, and their tests, that the settings no longer build; the one being written stays."""
    gone = [k for k in ranges if k != building and split_test(k)[0] not in known]
    for key in gone:
        del ranges[key]
        log(f"Range {key} is no longer in `maps.mountains.ranges` – dropped from the catalog.")
    return gone


def migrate(data):
    """Every node of the catalog on today's keys; a run on older code may still write old ones."""
    move_mountains(data)
    pending = [v for k, v in data.items() if not k.startswith("_") and isinstance(v, dict)]
    while pending:
        node = pending.pop()
        if isinstance(node.get("maps"), dict):
            migrate_node(node["maps"])
        for sub in NESTS:
            pending += [v for v in (node.get(sub) or {}).values() if isinstance(v, dict)]
    return data


def published_maps(path, cat):
    """`maps` of the node at `cat` in the catalog at `path`, or {}."""
    try:
        with open(path) as f:
            data = migrate(json.load(f))
    except (OSError, ValueError):
        return {}
    if len(cat) > 1 and cat[0] == names.MOUNTAINS:
        node = ((data.get(names.MOUNTAINS) or {}).get(names.RANGES) or {}).get(cat[1]) or {}
    else:
        node = data.get(cat[0]) or {}
        for nest, key in zip(("regions", "subregions"), cat[1:3]):
            node = (node.get(nest) or {}).get(key) or {}
    maps = node.get("maps")
    return maps if isinstance(maps, dict) else {}


def published_record(maps, kind, fmt):
    record = ((maps.get(kind or "base") or {}).get("formats") or {}).get(fmt)
    return record if isinstance(record, dict) else None


def unchanged(maps, kind, fmt, sha, live):
    """The published record of `kind` in `fmt` when it holds `sha` and its file is on Drive."""
    record = published_record(maps, kind, fmt)
    if not sha or not record or record.get("sha256") != sha or live is None:
        return None
    return record if link_id(record) in live else None


def write_package(maps, kind, name, size, fid, fmt, at_ts=None, sha="", models=None, published=None):
    """One package in one format into a `maps` entry; the top mirrors the ZIP for older readers."""
    kept = published_record(maps if published is None else published, kind, fmt)
    if kept and sha and kept.get("sha256") == sha and link_id(kept) == fid:
        # the file not uploaded again keeps its date, or an app comparing dates updates it
        record = dict(kept)
    else:
        record = {
            "file": name,
            "size": size,
            "link": folder.file_link(fid),
            "download": folder.download_link(fid),
            # provenance per package: wiki is built by another pipeline
            "run": env("GITHUB_RUN_NUMBER"),
        }
        if at_ts is not None:
            record["updated_ts"] = at_ts
        # contents, not date: the same build twice is no new map for the app
        if sha:
            record["sha256"] = sha
    entry = maps.setdefault(kind or "base", {})
    entry.setdefault("formats", {})[fmt] = record
    # an entry without a top is one without a link, and breaks the country in the app
    if fmt == "zip" or "zip" not in entry["formats"]:
        entry.update(record)
    try:
        meta = packages.package(kind or "base")
    except SystemExit:
        return
    entry["app"] = meta["app"]
    entry["symbol"] = meta["symbol"]
    entry["detail"] = meta["app_detail"]
    entry["description"] = meta["description"]
    if meta.get("part_of"):
        entry["part_of"] = meta["part_of"]
    credits = packages.credits(kind or "base", models)
    if credits:
        entry["credits"] = credits


def name_finer_heights(node):
    """A country without the 2 m heights says that its regions bring them."""
    maps = node.get("maps") or {}
    regions = (node.get("regions") or {}).values()
    if "terrain" not in maps or "terrain_advanced" in maps:
        return
    if any("terrain_advanced" in (r.get("maps") or {}) for r in regions if isinstance(r, dict)):
        maps["terrain"]["detail"] = (
            packages.package("terrain")["app_detail"] + "; the 2 m heights come with its regions"
        )


def link_id(record):
    """File id from `download`/`link` of one package record, or ""."""
    if not isinstance(record, dict):
        return ""
    return folder.id_from_link(record.get("download")) or folder.id_from_link(record.get("link"))


def is_dead(record, live, protected):
    """Does this record point at a file no longer on Drive?"""
    fid = link_id(record)
    return bool(fid) and fid not in live and fid not in protected


def revival(record, live):
    """New id of a file of the same name in the folder, or "" – with two matches, none."""
    name = record.get("file") if isinstance(record, dict) else None
    if not name:
        return ""
    matches = [fid for fid, title in live.items() if title == name]
    return matches[0] if len(matches) == 1 else ""


def revive(record, live):
    """Point the record at the live file of its name. True = done."""
    fid = revival(record, live)
    if not fid:
        return False
    record["link"] = folder.file_link(fid)
    record["download"] = folder.download_link(fid)
    return True


def prune_dead(maps, live, protected=()):
    """Match an entry's links with the real folder, by format. `(fixed, dropped)`."""
    fixed, dropped = [], []
    for kind in sorted(maps):
        entry = maps[kind]
        if not isinstance(entry, dict):
            continue
        fell = []
        formats = entry.get("formats")
        if isinstance(formats, dict):
            for fmt in sorted(formats):
                if not is_dead(formats[fmt], live, protected):
                    continue
                label = f"{kind}/{fmt} ({formats[fmt].get('file') or '?'})"
                if revive(formats[fmt], live):
                    fixed.append(label)
                else:
                    fell.append(label)
                    del formats[fmt]
            if not formats:
                entry.pop("formats", None)
        live_formats = entry.get("formats") or {}
        if live_formats:
            if is_dead(entry, live, protected):
                entry.update(live_formats.get("zip") or live_formats[sorted(live_formats)[0]])
            dropped += fell
            continue
        # without formats the top decides alone; one message, not two
        if is_dead(entry, live, protected):
            label = f"{kind} ({entry.get('file') or '?'})"
            if revive(entry, live):
                fixed.append(label)
                dropped += fell
            else:
                dropped.append(label)
                del maps[kind]
        else:
            dropped += fell
    return fixed, dropped


def tidy(maps, retired=(), live=None, protected=()):
    """Drop what no longer belongs in an entry – and say so."""
    for kind in retired:
        if maps.pop(kind, None) is not None:
            log(
                f"Package `{kind}` no longer exists (its contents moved to other "
                f"packages) – dropped from the catalog entry."
            )
    if live is None:
        return
    fixed, dropped = prune_dead(maps, live, protected)
    for label in fixed:
        log(
            f"::warning::The catalog link to {label} pointed nowhere, but a file of "
            f"that name IS in the map folder – relinked it. (A run uploaded the "
            f"package but its catalog write never reached the branch.)"
        )
    for label in dropped:
        log(
            f"::warning::The catalog linked {label}, but no such file is in the "
            f"map folder on Drive, not even under another id – dropped."
        )


def write(path, data, label):
    """Write the catalog when it really changed; minified but sorted, so diffs stay real."""
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n"
    try:
        with open(path) as f:
            if f.read() == text:
                log(f"{path}: same as before – unchanged.")
                return False
    except OSError:
        pass
    with open(path, "w") as f:
        f.write(text)
    log(f"{path}: {label}")
    return True


def write_parts(maps, parts):
    """Parts of the `base` package – no package of their own, so sized here; `0` too."""
    entry = maps.get("base")
    if entry is None:
        return  # this run didn't upload the base map
    if not parts:
        entry.pop("parts", None)
        return
    entry["parts"] = {k: dict(v) for k, v in parts.items()}


COMMENT = (
    "Map catalog of finished maps on Google Drive – which there are and "
    "where. The top key is the country, under it `regions` and `subregions`; "
    "`mountains` is no country but the category of ranges (`ranges`); "
    "`id` names a node uniquely across the catalog (its osm.fr path); keys starting with `_` are catalog metadata, not countries. Written at the "
    "end of a build by workers/deploy/publish-map.py; never edited by hand."
)
COMMENT_TEST = (
    "QUICK TEST runs – terrain covers only a few km² of the cut-out, so "
    "these are NOT maps to download; finished maps are in maps.json. "
)


def online_aerial(sources):
    """The photo sources whose server goes deeper than their packages, as the app reads them."""
    return {
        key: {"online": source["url"], "online_maxzoom": source["online_maxzoom"]}
        for key, source in sources.items()
        if str(source.get("url", "")).startswith("https://") and source.get("online_maxzoom")
    }


def name_online_aerial(data, sources):
    """Under `mountains`, as an unknown top-level key would read as a country to the app."""
    category = data.get(names.MOUNTAINS)
    if not isinstance(category, dict):
        return
    online = online_aerial(sources)
    if online:
        category["aerial_sources"] = online
    else:
        category.pop("aerial_sources", None)


def name_range_outlines(data):
    """Each range's cut-out, thinned; one cut by its box has none."""
    category = data.get(names.MOUNTAINS)
    if not isinstance(category, dict):
        return
    for key, node in (category.get(names.RANGES) or {}).items():
        # a quick test covers a few km² of the range, which its box says
        outline = None if split_test(key)[1] else range_outlines.for_catalog(key)
        if outline:
            node["outline"] = outline
        else:
            node.pop("outline", None)


# catalog fields of a layer beside `<layer>_maxzoom`
LAYER_FIELDS = {
    "contours": ("contour_interval", "dem_source"),
    "rocks": ("rock_slope", "rock_source"),
    "terrain": ("terrain_source",),
}


def keep_layers(entry, old, kept):
    """The packages in `kept` stayed as published, so the entry says of them what it said."""
    for layer in (k for key in kept for k in packages.package(key).get("manifest") or ()):
        for field in (f"{layer}_maxzoom", *LAYER_FIELDS.get(layer, ())):
            entry.pop(field, None)
            if field in old:
                entry[field] = old[field]
        tiles = entry.setdefault("tiles", {})
        tiles.pop(layer, None)
        if layer in (old.get("tiles") or {}):
            tiles[layer] = old["tiles"][layer]

        def says(piece, layer=layer):
            return piece in (layer, f"no_{layer}") or piece.startswith(f"{layer}_")

        entry["layers"] = [p for p in entry["layers"] if not says(p)] + [p for p in old.get("layers") or () if says(p)]
    if not entry.get("tiles"):
        entry.pop("tiles", None)


def write_catalog(
    path,
    parts,
    regions,
    uploaded,
    man,
    only="",
    merge=False,
    cat=None,
    layers=None,
    owns=None,
    base_parts=None,
    retired=(),
    live=None,
    drive=None,
    kept=(),
):
    """Add (or overwrite) an entry in `maps.json`. True when it changed.

    `uploaded` is `(kind, name, size, id, format, sha)`; `owns` the kinds this run decides.
    """
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    # so `catalog.sh` can tell this run's change from another job's
    try:
        with open(write_base(path), "w") as f:
            json.dump(data, f, ensure_ascii=False, sort_keys=True)
    except OSError as exc:
        log(
            f"::warning::The catalog before the write couldn't be kept ({exc}) – "
            f"the commit carries the whole file, not just this change."
        )
    migrate(data)
    is_test = os.path.basename(path) == CATALOG_TEST
    data["_comment"] = (COMMENT_TEST if is_test else "") + COMMENT
    data["_updated_ts"] = now()

    cat = cat or parts
    mountain = len(cat) > 1 and cat[0] == names.MOUNTAINS
    if mountain:
        category = data.setdefault(names.MOUNTAINS, {})
        category["name"] = MOUNTAINS_NAME
        ranges = category.setdefault(names.RANGES, {})
        # the old ones go as the new ones come, so the app is never left without a range
        retire_ranges(ranges, set(map_settings.mountains()), cat[1])
        node = ranges.setdefault(cat[1], {})
        name_node(node, regions, cat[1], "mountain")
    else:
        country = data.setdefault(cat[0], {})
        name_node(country, regions, cat[0], "region")
        node = country  # a whole-country build ends here
    if len(cat) > 1 and not mountain:
        regs = country.setdefault("regions", {})
        node = regs.setdefault(cat[1], {})
        name_node(node, regions, cat[1], "region")
    if len(cat) > 2 and not mountain:
        subs = node.setdefault("subregions", {})
        node = subs.setdefault(cat[2], {})
        name_node(node, regions, cat[2], "area")
    # every build, or the sources wait for the next range build to be published
    name_online_aerial(data, map_settings.aerial_sources())

    reg = region_entry(man)
    if only:
        # an addition, not a rewrite: a separate pipeline knows only its package
        name_node(node, regions, cat[-1], "region")
        node["drive"] = drive or node.get("drive") or "/".join(parts)
        # `updated_ts` and `run` of the region say which run built the map
        node.setdefault("updated_ts", data["_updated_ts"])
        node.setdefault("run", env("GITHUB_RUN_NUMBER"))
        maps = node.setdefault("maps", {})
        for kind, name, size, fid, fmt, sha in uploaded:
            write_package(
                maps, kind, name, size, fid, fmt, at_ts=data["_updated_ts"], sha=sha, models=region_models(man, reg)
            )
        tidy(maps, retired, live, {fid for _k, _n, _v, fid, _f, _s in uploaded})
        name_finer_heights(node)
        stamp_ids(data, regions)
        return write(path, data, f"added package {only} to {'/'.join(cat)}")
    entry = {
        "name": node.get("name"),
        "drive": drive or "/".join(parts),
        # the entry is written whole, so creation = rewrite
        "updated_ts": data["_updated_ts"],
        "run": env("GITHUB_RUN_NUMBER"),
        "layers": list(layers or []),
        "maps": {},
    }
    if mountain:
        # the country whose data the range is made of
        entry["country"] = names.mountain_country() or node.get("country")
    # what a choice needs before unpacking: every zoom cap and every DEM source
    for k in (
        "bbox",
        "maxzoom",
        "contours_maxzoom",
        "contour_interval",
        "rocks_maxzoom",
        "rock_slope",
        "dem_source",
        "rock_source",
        "trails_maxzoom",
        "features_maxzoom",
        "points_maxzoom",
        "transport_maxzoom",
        "paths_maxzoom",
        "boundaries_maxzoom",
        "water_maxzoom",
        "rail_maxzoom",
        "history_maxzoom",
        "names_maxzoom",
        "ski_maxzoom",
        "buildings_maxzoom",
        "terrain_advanced_maxzoom",
        "aerial_summer_maxzoom",
        "aerial_winter_maxzoom",
        "orthophoto_maxzoom",
        "orthophoto_source",
        "countries",
        "eaws",
        "bulletin",
    ):
        if reg.get(k) is not None:
            entry[k] = reg[k]
    tiles = tiles_paths(man, reg)
    if tiles:
        entry["tiles"] = tiles
    if tiles.get("terrain"):
        if man.get("dem_maxzoom") is not None:
            entry["terrain_maxzoom"] = man["dem_maxzoom"]
        if man.get("dem_source"):
            entry["terrain_source"] = man["dem_source"]
    area_bbox = env("AREA_BBOX")
    test_km2 = env("TEST_KM2", "0")
    if test_km2 not in ("", "0"):
        # the key number of a test: the map is the region, the terrain just that square
        entry["test_km2"] = test_km2
    if area_bbox and not mountain and (len(parts) > 2 or test_km2 not in ("", "0")):
        try:
            entry["area_bbox"] = [float(v) for v in area_bbox.split(",")]
        except ValueError:
            pass
    old_maps = node.get("maps") or {}
    if merge:
        entry["maps"] = {k: dict(v) for k, v in old_maps.items()}
    else:
        if owns is None:
            raise SystemExit(
                "::error::`write_catalog` without `owns=`: there is no telling which "
                "packages this run decides and which belong to another pipeline. "
                "Pass the kinds of `uploaded` (publish-map.py does)."
            )
        decided = set(owns)
        entry["maps"] = {k: dict(v) for k, v in old_maps.items() if k not in decided}
    if merge:
        # what this run doesn't know it must not delete – with `merge` the catalog is the base
        known = {k: v for k, v in node.items() if k != "maps" and k not in NESTS}
        known.update(entry)
        entry = known
    keep_layers(entry, node, kept)
    for kind, name, size, fid, fmt, sha in uploaded:
        write_package(
            entry["maps"],
            kind,
            name,
            size,
            fid,
            fmt,
            at_ts=data["_updated_ts"],
            sha=sha,
            models=region_models(man, reg),
            published=old_maps,
        )
    # a format this run didn't build stays until its own job replaces it
    for kind in {k or "base" for k, *_ in uploaded}:
        formats = entry["maps"][kind].setdefault("formats", {})
        for fmt, rec in ((old_maps.get(kind) or {}).get("formats") or {}).items():
            formats.setdefault(fmt, dict(rec))
    if base_parts is not None:
        write_parts(entry["maps"], base_parts)
    # only now, with this run's packages in; those are protected
    tidy(entry["maps"], retired, live, {fid for _k, _n, _v, fid, _f, _s in uploaded})

    # nested nodes belong to the node, not to this map
    keep = {k: node[k] for k in NESTS if k in node}
    node.clear()
    node.update(entry)
    node.update(keep)
    name_finer_heights(node)
    if mountain:
        name_mountain_countries(category, map_settings.mountain_countries())
    # every build, or a range waits for its own next one
    name_range_outlines(data)

    stamp_ids(data, regions)
    foreign = [k for k in entry["maps"] if k not in {(kind or "base") for kind, *_ in uploaded}]
    return write(
        path,
        data,
        f"wrote map {'/'.join(cat)} "
        f"({len(entry['maps'])} packages, "
        + (f"{len(foreign)} of them from another pipeline ({', '.join(sorted(foreign))}), " if foreign else "")
        + f"folder {'/'.join(parts)})",
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["--file"]:
        print(catalog_file())
    elif sys.argv[1:2] == ["--migrate"]:
        known = map_settings.regions()
        for p in sys.argv[2:]:
            with open(p) as f:
                d = json.load(f)
            d = stamp_ids(migrate(d), known)
            name_range_outlines(d)
            write(p, d, "migrated to today's keys")
    else:
        raise SystemExit(
            "::error::workers/deploy/catalog.py alone answers only `--file` (which "
            "catalog to write – maps.json, or maps-test.json for a quick test) and "
            "`--migrate <catalog>…`. The catalog is written by workers/deploy/publish-map.py."
        )
