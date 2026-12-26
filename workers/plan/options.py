#!/usr/bin/env python3
"""A run's settings from `config/map-settings.json` for a region or a range; an unknown key is an error.

    python3 workers/plan/options.py --region=presovsky --rebuild=rocks \\
        --test=true --publish-pages=true --out=$GITHUB_OUTPUT
    python3 workers/plan/options.py --mountain=vysoke_tatry --summary=summary.md
"""

import argparse
import json
import os
import shlex
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_WORKERS = os.path.dirname(_HERE)
_DATA = os.path.join(os.path.dirname(_WORKERS), "config")
# the category beside the countries, as in maps.json
MOUNTAINS = "mountains"

sys.path.insert(0, os.path.join(_WORKERS, "lib"))
import map_settings  # noqa: E402
import region_rocks  # noqa: E402
from cell import terrain_zoom_for, tile_m_per_px  # noqa: E402

SETTINGS_NAME = map_settings.NAME
SETTINGS = map_settings.PATH


class SettingsError(Exception):
    pass


# every setting and what it means; the values are in config/map-settings.json
DESCRIPTIONS = {
    "crop_bbox": "crop the region to west,south,east,north",
    "area_bbox": "own cut-out W,S,E,N instead of the range picked",
    # 4 km², not 2: on two a rock area often hit nothing
    "test_km2": "square size with the `test` switch on (km²)",
    "test_at": "centre of the test square `lon,lat` (empty = centre of the cut-out)",
    "reuse_layers": ("don't compute a height-model layer already made with these settings"),
    "size_limit_mb": "budget of the whole site in MB",
    "auto_shrink": "lower the tile zoom when they don't fit",
    "ugkk_fallback": "when DMR 5.0 is missing for the cut-out, use Sonny",
    "ugkk_urls": "direct URLs to ÚGKK data (last resort)",
    "contour_maxzoom": "max zoom of contour tiles",
    # contours climb while the budget has room, so the floor alone caps nothing
    "contour_maxzoom_cap": "highest zoom contours may climb to",
    "contour_lowland_m": ("below this height contours keep every second line (0 = off)"),
    # 16 is Planetiler's hard cap; overzoom does the rest
    "rock_maxzoom": "max zoom of rock tiles (Planetiler caps at 16)",
    "rock_solid": ("1 = one rock class (no area inside another), 0 = steep/cliff classes as before"),
    # holes are gullies and ledges – the very shape rocks are computed for
    "rock_fill_holes": ("1 = fill holes in rocks (solid areas instead of shape) – not recommended"),
    # `auto` picks the grid from the DEM cell and the time budget, and says why
    "rock_res": "grid for the rock outline in metres, or `auto`",
    "contour_smoothing": "DEM smoothing in arc seconds",
    "trails_maxzoom": "max zoom of waymarked trail tiles",
    "trails_local_minzoom": "zoom local marked routes start at",
    # `auto` = the lowest zoom whose pixel is finer than the model cell
    "terrain_maxzoom": "max zoom of height tiles (auto = by the model grid)",
    "terrain_frac_bits": ("fraction bits of a height (auto = by the pixel, 0 = whole metres)"),
    # MapLibre is the only reader and iOS 14+ decodes WebP
    "terrain_format": "image format of height tiles: png or webp (lossless)",
    # public AWS tiles are global and coarse, so no 3D on them
    "terrain_3d": "3D terrain in the style (auto = when we have our own height tiles)",
    # a package of its own beside the base terrain; DMR 5.0 is Slovak, ranges keep theirs
    "terrain_advanced": "the advanced height model to z16 from DMR 5.0 at 2 m (auto = Slovak regions)",
    "terrain_advanced_maxzoom": "max zoom of the advanced height model",
    # trails have no source choice – the same PBF as the map
    "trails": "make waymarked trails from OSM relations",
    "features": "make landscape features OpenMapTiles lacks",
    "routing": ("build the routing network of this region – it rides in the base map and in package `roads`"),
    "transport": ("make roads with road limits and ferries – package `roads` – and paths and steps – package `paths`"),
    # 14, not 15: the schema's highest `min_zoom` is 14
    "transport_maxzoom": "max zoom of road network tiles",
    "boundaries": ("make area boundaries and their names – package `boundaries`"),
    # 12: past it only settlement points are added (`min_zoom: 10`)
    "boundaries_maxzoom": "max zoom of boundary tiles",
    "water": "make water (rivers, lakes, sea) – package `water`",
    # 14: the schema's highest `min_zoom` is 13, one more is headroom
    "water_maxzoom": "max zoom of water tiles",
    "rail": ("make railways with stations and the track network for navigation – package `railways`"),
    # 15: kilometre posts start at z15
    "rail_maxzoom": "max zoom of railway tiles",
    "history": (
        "make army and history (military, historic, mines, embankments, abandoned and disused) – package `history`"
    ),
    # 14: the schema's highest `min_zoom` is 13, one more is headroom
    "history_maxzoom": "max zoom of army and history tiles",
    "names": (
        "make geographical names (cities, villages, settlements, mountains, "
        "valleys, plains, regions, woods) – package `names`"
    ),
    # 14: the schema's highest `min_zoom` is 12, two more are headroom
    "names_maxzoom": "max zoom of geographical names tiles",
    "ski": ("make ski & winter (ski areas, pistes, lifts, cross-country trails, winter paths) – package `ski`"),
    # 14: the schema's highest `min_zoom` is 13, one more is headroom
    "ski_maxzoom": "max zoom of ski and winter tiles",
    "buildings": ("make settlements – buildings with floor area and name – package `settlements`"),
    # 14: the schema's highest `min_zoom`, past it tiles only grow
    "buildings_maxzoom": "max zoom of settlement tiles",
    # from DMR 5.0, 5 m is a good default nearly everywhere
    "contour_interval": "contour interval in metres (10 = sparser)",
    # 15, not 14: the schema has classes with `min_zoom: 15`
    "features_maxzoom": "max zoom of landscape feature tiles",
    # clipping tiles to the region outline (`workers/lib/region-clip.sh`); off for now
    "region_clip": "clip tiles to the region outline (off for now)",
    "publish": "upload the finished map as ZIPs to Google Drive",
    # downloaded only when the region's articles are in neither cache nor catalog
    "wikipedia": ("Wikipedia articles for the region's objects (workflow “Build wiki” called from the build)"),
    # `.aar` is a job of its own on macOS – `aa` exists nowhere else
    "apple_archive": "upload the map as .aar too (Apple Archive, a macOS job)",
    # empty = the newest asset for the cut-out
    "rock_img_asset": "exact asset name of rocks from hillshading (empty = compute in this run)",
    # tuning the pipeline the build calls itself (shading-rocks.yml)
    "rock_img_zoom": "zoom of hillshading tiles (auto = the highest under the cap)",
    "rock_img_options": ('switches for rocks from hillshading, e.g. "fill=40 min_hole=5"'),
    "maxzoom": "max zoom of map tiles – Planetiler goes to 16 at most",
    "map_simplify": (
        "Planetiler's default simplification and minimum feature size at max zoom (false = keep everything)"
    ),
    # the style draws house numbers from z17, overzoomed from z16
    "housenumber_minzoom": "lowest zoom with house numbers in map tiles",
    "custom_pbf_url": "own region – URL of a .osm.pbf",
    "custom_name": "own region – display name",
    "custom_bbox": "own region – bbox W,S,E,N",
    "contour_source": "height model of contours (none = don't make)",
    "rock_source": "rocks from a height model's slope, `shading` = from hillshading, or none",
    "shading_source": "height model of hillshading and 3D terrain (none = don't make)",
    # a range ends where its model does; this one goes on past it, under the box's edges
    "dem_fill": "a range's height model beyond its own model's coverage (none = no fill)",
    "rock_slope": "from which slope (°) terrain is rock (50 = faces, 40 = steep slopes too)",
    "aerial_summer": "summer aerial photo source, a key of `sources.aerial` (empty = none)",
    "aerial_winter": "winter aerial photo source, a key of `sources.aerial` (empty = none)",
    "aerial_maxzoom": "deepest zoom of aerial photos (empty = the source's own)",
    "orthophoto": "a region's orthophoto package source, a key of `sources.aerial` (empty = none)",
    "orthophoto_maxzoom": "deepest zoom of the orthophoto package (empty = the source's own)",
}

# settings that moved between inputs – so they don't fail as "unknown"
MOVED = {
    "test": "is a switch in the form (quick test on a few km²), not a setting. "
    "The square size is the setting `test_km2`",
    "publish_pages": "is a switch in the form (deploy to GitHub Pages), not a "
    "setting. Publishing to Drive is the setting `publish`",
    "wiki_langs": "is an input of the workflow “Build wiki” (wiki.yml) – English "
    "and the country's language are added by themselves",
    "wiki_format": "no longer exists: articles are always plain text",
    "wiki_max": "is an input of the workflow “Build wiki” (wiki.yml)",
    "dem_source": "split into three settings – `contour_source`, `rock_source` and `shading_source`",
    "layers": "no longer exists: a layer is on when it has a source "
    "(`none` = don't make). Trails are turned off with `trails: false`",
    "rocks": "no longer exists: rocks are turned off with `rock_source: none`",
}

# former Slovak names, still carried by the forms of older runs ("Re-run")
OPTION_ALIAS = {"navigacia": "routing", "rock_plne": "rock_solid", "rock_zapln_diery": "rock_fill_holes"}
SOURCE_ALIAS = {"ziadne": "none", "tienovanie": "shading"}

# the choice that turns a layer off; a word, so "nothing" is a visible choice
NONE = "none"

# rocks have one more source that reads no DEM: polygons from hillshading
ROCK_FROM_SHADING = "shading"
# a country's rocks, joined from what its regions published; never set by hand
ROCK_FROM_REGIONS = "regions"

# the only model with a 2 m form for a whole region
ADVANCED_SOURCE = "dmr5"

# a parent region's children carry these; computed for a whole country they outgrow a runner
PARENT_SKIPS = {
    "rock_source": "Rocks aren't",
    "terrain_advanced": "The advanced height model (2 m) isn't",
}

# one choice instead of three checkboxes – the form holds ten inputs at most
REBUILD = {
    "nothing": (),
    "contours": ("contours_rebuild",),
    "rocks": ("rocks_rebuild",),
    "terrain": ("terrain_rebuild",),
    "articles": ("wiki_rebuild",),
    "aerial": ("aerial_rebuild",),
    "everything": ("contours_rebuild", "rocks_rebuild", "terrain_rebuild", "wiki_rebuild", "aerial_rebuild"),
}
# only a mountain package has photos; the region form doesn't offer these
MOUNTAIN_REBUILDS = ("aerial",)
# former values → today's; translated aloud, "Re-run" carries the old form
REBUILD_ALIAS = {
    "teren": "terrain",
    "nic": "nothing",
    "vrstevnice": "contours",
    "skaly": "rocks",
    "tienovanie": "terrain",
    "clanky": "articles",
    "vsetko": "everything",
}
# the flags `rebuild` switches – one list, so none can be forgotten
REBUILD_FLAGS = ("contours_rebuild", "rocks_rebuild", "terrain_rebuild", "wiki_rebuild", "aerial_rebuild")

# what `rebuild` does NOT redo; said aloud, or "everything" reads as a lie
REBUILD_OUTSIDE = [
    (
        "the height model (DEM)",
        "read from Drive once and kept in the store; its shape is carried by the "
        "STORE NAME (today `dem-dmr5-v3`), so a changed rule changes the name and "
        "`check-dem` refills it itself",
    ),
    (
        "packages on Drive (ZIP/AAR) and the catalog (`maps.json`, for a test `maps-test.json`)",
        "overwritten by EVERY run that makes them (upload, then delete the old); "
        "a package of a layer the run didn't make is deleted",
    ),
]


def load_settings(path=None):
    return map_settings.load(path)


def as_text(value):
    """A JSON value as the `opt_*` string the jobs read."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return f"{value:g}"
    return str(value)


def layers(settings, regions, region="", mountain=""):
    """`[(origin, settings)]` from the general to the specific."""
    maps = settings.get("maps") or {}
    out = [("defaults", settings.get("defaults") or {})]
    if mountain:
        cat = maps.get(MOUNTAINS) or {}
        ranges = cat.get("ranges") or {}
        if mountain not in ranges:
            raise SettingsError(f"Mountain range “{mountain}” isn't in `maps.{MOUNTAINS}.ranges` of {SETTINGS_NAME}.")
        out.append((MOUNTAINS, cat.get("settings") or {}))
        out.append((f"{MOUNTAINS} › {mountain}", ranges[mountain].get("settings") or {}))
    elif region:
        if region not in regions:
            raise SettingsError(f"Region “{region}” isn't in `regions` of {SETTINGS_NAME}.")
        country = regions[region].get("country") or region
        node = maps.get(country) or {}
        out.append((country, node.get("settings") or {}))
        if region != country:
            own = (node.get("regions") or {}).get(region) or {}
            out.append((f"{country} › {region}", own.get("settings") or {}))
    return out


def resolve(settings, regions, region="", mountain=""):
    """`({key: text}, {key: origin})`; a key unknown anywhere is an error."""
    values, origin = {}, {}
    for where, part in layers(settings, regions, region, mountain):
        for k, v in part.items():
            if k.startswith("_"):
                continue
            if k in MOVED:
                raise SettingsError(f"“{k}” in `{where}` {MOVED[k]}.")
            if k not in DESCRIPTIONS:
                raise SettingsError(
                    f"Unknown setting “{k}” in `{where}` of {SETTINGS_NAME}. Known: {', '.join(sorted(DESCRIPTIONS))}"
                )
            values[k], origin[k] = as_text(v), where
    missing = sorted(set(DESCRIPTIONS) - set(values))
    if missing:
        raise SettingsError(f"{SETTINGS_NAME} `defaults` lacks {', '.join(missing)}.")
    return values, origin


def rocks_of_regions(path, regions, region):
    """The regions of `region` without published rocks, by the catalog at `path`."""
    try:
        with open(path, encoding="utf-8") as f:
            return region_rocks.published(json.load(f), regions, region)[1]
    except (OSError, ValueError):
        return region_rocks.children(regions, region)


def skip_text(region, key, kids):
    return (
        f"{PARENT_SKIPS[key]} made for {region}: a whole country is too large for one run, "
        f"its {len(kids)} regions have their own."
    )


def photo_gaps(settings, mountain, values):
    """`{season: [ISO]}` – countries the range lies in that its photo source doesn't cover."""
    if not mountain:
        return {}
    countries = (map_settings.mountains(settings=settings).get(mountain) or {}).get("countries") or []
    known = map_settings.aerial_sources(settings=settings)
    out = {}
    for season in ("summer", "winter"):
        covers = (known.get(values[f"aerial_{season}"]) or {}).get("covers")
        missing = [c for c in countries if covers and c not in covers]
        if missing:
            out[season] = missing
    return out


def gap_text(mountain, season, source, covers, missing):
    return (
        f"{season.capitalize()} photos of {mountain} ({source}) cover only "
        f"{', '.join(covers)} – the range lies in {', '.join(missing)} too, where the "
        f"map shows through without them."
    )


def aerial_source(settings, key, season):
    """The source entry of `aerial_<season>`, `{}` when the map has none."""
    if not key:
        return {}
    known = map_settings.aerial_sources(settings=settings)
    if key not in known:
        raise SettingsError(
            f"`aerial_{season}: {key}` isn't in `sources.aerial` of {SETTINGS_NAME}. Known: {', '.join(sorted(known))}"
        )
    if known[key].get("season") != season:
        raise SettingsError(f"`aerial_{season}: {key}` is a {known[key].get('season')} source.")
    return known[key]


def orthophoto_source(settings, key):
    """The source entry of `orthophoto`, `{}` when the region has none."""
    if not key:
        return {}
    known = map_settings.aerial_sources(settings=settings)
    if key not in known:
        raise SettingsError(
            f"`orthophoto: {key}` isn't in `sources.aerial` of {SETTINGS_NAME}. Known: {', '.join(sorted(known))}"
        )
    return known[key]


def pick_source(what, value, allowed):
    """Check one source choice; return it, or None on error."""
    value = (value or NONE).strip()
    if value in SOURCE_ALIAS:
        print(f"::notice::`{value}` for {what} is `{SOURCE_ALIAS[value]}` today – taking it as that.")
        value = SOURCE_ALIAS[value]
    if value in allowed:
        return value
    print(f"::error::Unknown source “{value}” for {what}. Known: {', '.join(allowed)}", file=sys.stderr)
    return None


def check_bool(values, key, label=""):
    """True when `key` is true/false; says so otherwise."""
    if values[key] in ("true", "false"):
        return True
    print(
        f"::error::Option “{key}”{f' ({label})' if label else ''} must be true or false, not “{values[key]}”.",
        file=sys.stderr,
    )
    return False


def check_int(values, key, lo, hi):
    """True when `key` is a whole number from `lo` to `hi`; says so otherwise."""
    v = values[key].strip()
    if v.isdigit() and lo <= int(v) <= hi:
        values[key] = str(int(v))
        return True
    print(f"::error::Option “{key}” must be a whole number from {lo} to {hi}, not “{values[key]}”.", file=sys.stderr)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--options", default="", help="key=value over the settings, for a run by hand")
    ap.add_argument("--rebuild", default="nothing")
    ap.add_argument(
        "--contour-source", default="", help="height source for contours, or `none` (empty = the settings')"
    )
    ap.add_argument("--maps", default=region_rocks.CATALOG, help="the catalog the regions' rocks are looked up in")
    ap.add_argument("--rock-source", default="", help="rock source: a height model, `shading`, or `none`")
    ap.add_argument("--shading-source", default="", help="height source for hillshading and 3D terrain, or `none`")
    ap.add_argument("--test", default="false", help="quick test switch: true = compute only a square of `test_km2` km²")
    ap.add_argument(
        "--publish-pages",
        default="true",
        help="GitHub Pages switch: false = the map is built and checked, not deployed",
    )
    ap.add_argument("--region", default="", help="region key of `regions`")
    ap.add_argument("--mountain", default="", help="range key of `maps.mountains.ranges`")
    ap.add_argument("--settings", default="", help="path to map-settings.json (default beside the script)")
    ap.add_argument("--regions", default="", help="path to a map-settings.json for `regions` (default: --settings)")
    ap.add_argument("--out", default="")
    ap.add_argument("--summary", default="", help="where to add a block to the run summary (GITHUB_STEP_SUMMARY)")
    args = ap.parse_args()

    settings = load_settings(args.settings or None)
    regions = map_settings.regions(args.regions) if args.regions else map_settings.regions(settings=settings)
    try:
        values, origin = resolve(settings, regions, args.region, args.mountain)
    except SettingsError as exc:
        print(f"::error::{exc}", file=sys.stderr)
        return 1
    changed = {}
    for key, given in (
        ("contour_source", args.contour_source),
        ("rock_source", args.rock_source),
        ("shading_source", args.shading_source),
    ):
        if given:
            values[key] = changed[key] = given

    # shlex, not split(): a value may be quoted
    for token in shlex.split(args.options or ""):
        if "=" not in token:
            print(f"::error::Option “{token}” is not key=value.", file=sys.stderr)
            return 1
        k, v = token.split("=", 1)
        k = k.strip()
        if k in OPTION_ALIAS:
            print(f"::notice::Option `{k}` is `{OPTION_ALIAS[k]}` today – taking it as that.")
            k = OPTION_ALIAS[k]
        if k in MOVED:
            print(f"::error::“{k}” {MOVED[k]}. Remove it from `options`.", file=sys.stderr)
            return 1
        if k not in DESCRIPTIONS:
            print(f"::error::Unknown option “{k}”. Known options: {', '.join(sorted(DESCRIPTIONS))}", file=sys.stderr)
            return 1
        values[k] = v
        changed[k] = v

    # switch and size make one number: 0 = a real run, else the square side in km²
    test_on = (args.test or "false").strip().lower()
    if test_on not in ("true", "false"):
        print(f"::error::Switch “test” must be true or false, not “{args.test}”.", file=sys.stderr)
        return 1
    test_on = test_on == "true"

    size = (values["test_km2"] or "").strip()
    try:
        n = float(size)
    except ValueError:
        print(f"::error::Option “test_km2” must be a number in km², not “{size}”.", file=sys.stderr)
        return 1
    if n <= 0:
        # the switch turns it off, not a zero – or there are two levers for one thing
        print(
            f"::error::Option “test_km2” must be above zero "
            f"(“{size}”). The quick test is turned off by unticking the "
            f"switch “test”.",
            file=sys.stderr,
        )
        return 1
    if "test_km2" in changed and not test_on:
        print(
            "::error::`test_km2` makes sense only with the switch “test” on – "
            "nothing would be computed differently. Tick `test`, or remove "
            "`test_km2` from options.",
            file=sys.stderr,
        )
        return 1
    values["test_km2"] = f"{n:g}" if test_on else "0"

    # what may be picked where is the `for` of `sources.dem`
    srcs = map_settings.dem_sources(settings=settings)
    contour_src = pick_source(
        "contours (contour_source)",
        values["contour_source"],
        [NONE] + [k for k, v in srcs.items() if "contours" in v.get("for", [])],
    )
    rock_src = pick_source(
        "rocks (rock_source)",
        values["rock_source"],
        [NONE, ROCK_FROM_SHADING] + [k for k, v in srcs.items() if "rocks" in v.get("for", [])],
    )
    shading_src = pick_source(
        "hillshading (shading_source)",
        values["shading_source"],
        [NONE] + [k for k, v in srcs.items() if "shading" in v.get("for", [])],
    )
    if contour_src is None or rock_src is None or shading_src is None:
        return 1

    # a square or a crop of the country is as small as a region
    kids = [] if test_on or values["crop_bbox"].strip() else region_rocks.children(regions, args.region)
    skipped = []
    lacking = []
    if kids and rock_src != NONE:
        lacking = rocks_of_regions(args.maps, regions, args.region)
        rock_src = NONE if lacking else ROCK_FROM_REGIONS
        if lacking:
            skipped.append("rock_source")

    values["contour_source"] = contour_src
    values["rock_source"] = rock_src
    values["shading_source"] = shading_src

    fill_src = pick_source("the fill beyond the model (dem_fill)", values["dem_fill"], [NONE, *srcs])
    if fill_src is None:
        return 1
    # the jobs read an empty `DEM_FILL` as no fill
    values["dem_fill"] = "" if fill_src == NONE else fill_src

    if not check_int(values, "rock_slope", 1, 89):
        return 1
    aerial_zoom = values["aerial_maxzoom"].strip()
    if aerial_zoom and not check_int(values, "aerial_maxzoom", 0, 22):
        return 1
    for season in ("summer", "winter"):
        try:
            src = aerial_source(settings, values[f"aerial_{season}"], season)
        except SettingsError as exc:
            print(f"::error::{exc}", file=sys.stderr)
            return 1
        values[f"aerial_{season}_url"] = src.get("url", "")
        values[f"aerial_{season}_minzoom"] = as_text(src.get("minzoom"))
        values[f"aerial_{season}_maxzoom"] = (
            values["aerial_maxzoom"] if src and aerial_zoom else as_text(src.get("maxzoom"))
        )
    ortho_zoom = values["orthophoto_maxzoom"].strip()
    if ortho_zoom and not check_int(values, "orthophoto_maxzoom", 0, 22):
        return 1
    try:
        ortho = orthophoto_source(settings, values["orthophoto"])
    except SettingsError as exc:
        print(f"::error::{exc}", file=sys.stderr)
        return 1
    values["orthophoto_url"] = ortho.get("url", "")
    values["orthophoto_minzoom"] = as_text(ortho.get("minzoom"))
    values["orthophoto_maxzoom"] = ortho_zoom if ortho and ortho_zoom else as_text(ortho.get("maxzoom"))
    # one output, so a season matrix can pick its own with `fromJSON`
    values["aerial_sources"] = json.dumps({season: values[f"aerial_{season}"] for season in ("summer", "winter")})

    # `terrain_maxzoom: auto` is decided here only: cache key, asset name and
    # style attribution need the number
    tz = values["terrain_maxzoom"].strip().lower()
    if tz == "auto":
        cell = float(srcs.get(shading_src, {}).get("cell_m") or 20)
        values["terrain_maxzoom"] = str(terrain_zoom_for(cell))
        if shading_src != NONE:
            print(
                f"Height tiles: model {shading_src} has a {cell:g} m grid → maxzoom "
                f"z{values['terrain_maxzoom']} (pixel "
                f"{tile_m_per_px(int(values['terrain_maxzoom'])):.1f} m). "
                f"A fixed zoom can be forced with `terrain_maxzoom=13`."
            )
    elif not tz.isdigit():
        print(
            f"::error::Option “terrain_maxzoom” must be a number or `auto`, not “{values['terrain_maxzoom']}”.",
            file=sys.stderr,
        )
        return 1
    # with `shading` and `none` it is empty and nobody may download a DEM
    values["rock_dem"] = rock_src if rock_src in srcs else ""

    values["contour_lines"] = "true" if contour_src != NONE else "false"
    values["rocks"] = "true" if rock_src != NONE else "false"
    values["terrain"] = "true" if shading_src != NONE else "false"
    advanced = values["terrain_advanced"].strip().lower()
    if advanced == "auto":
        advanced = "true" if shading_src == ADVANCED_SOURCE and not args.mountain else "false"
    if kids and advanced == "true":
        advanced = "false"
        skipped.append("terrain_advanced")
    values["terrain_advanced"] = advanced
    if not check_bool(values, "terrain_advanced", "the advanced height model"):
        return 1
    if not check_int(values, "terrain_advanced_maxzoom", 14, 18):
        return 1
    # `contours` gates the whole job: both layers go into one .pmtiles
    values["contours"] = "true" if contour_src != NONE or rock_src != NONE else "false"
    # `trails=1` would silently turn trails off, found only on the map
    for key, label in (
        ("trails", ""),
        ("features", ""),
        ("transport", ""),
        ("boundaries", "boundaries"),
        ("water", "water"),
        ("rail", "railways"),
        ("buildings", "settlements"),
        ("history", "history"),
        ("names", "names"),
        ("ski", "ski"),
        ("routing", ""),
        ("apple_archive", ""),
        ("wikipedia", ""),
        ("publish", ""),
        ("map_simplify", ""),
    ):
        if not check_bool(values, key, label):
            return 1
    for key, lo, hi in (
        ("contour_maxzoom_cap", 8, 16),
        ("housenumber_minzoom", 0, 17),
        ("trails_local_minzoom", 8, 16),
    ):
        if not check_int(values, key, lo, hi):
            return 1
    bits = values["terrain_frac_bits"].strip().lower()
    if bits != "auto" and not check_int(values, "terrain_frac_bits", 0, 8):
        return 1
    values["terrain_frac_bits"] = bits
    if values["terrain_format"] not in ("png", "webp"):
        print(
            f"::error::Option “terrain_format” must be png or webp, not “{values['terrain_format']}”.", file=sys.stderr
        )
        return 1
    try:
        lowland = float(values["contour_lowland_m"])
    except ValueError:
        lowland = -1
    if lowland < 0:
        print(
            f"::error::Option “contour_lowland_m” must be a height in metres, "
            f"0 or more, not “{values['contour_lowland_m']}”.",
            file=sys.stderr,
        )
        return 1
    values["contour_lowland_m"] = f"{lowland:g}"
    # a switch in the form, but the script can be run by hand
    pages_on = (args.publish_pages or "true").strip().lower()
    if pages_on not in ("true", "false"):
        print(f"::error::Switch “publish_pages” must be true or false, not “{args.publish_pages}”.", file=sys.stderr)
        return 1
    values["publish_pages"] = pages_on

    # or `contour_interval=five` fails in `gdal_contour`, an hour in
    try:
        interval = float(values["contour_interval"])
    except ValueError:
        print(
            f"::error::Option “contour_interval” must be a number in metres, not “{values['contour_interval']}”.",
            file=sys.stderr,
        )
        return 1
    if interval <= 0:
        print(
            f"::error::Option “contour_interval” must be above zero "
            f"(“{values['contour_interval']}”). Contours are turned off by "
            f"picking `contour_source: none`.",
            file=sys.stderr,
        )
        return 1
    values["contour_interval"] = f"{interval:g}"

    rebuild = (args.rebuild or "nothing").strip()
    if rebuild in REBUILD_ALIAS:
        print(f"::notice::`rebuild: {rebuild}` is `{REBUILD_ALIAS[rebuild]}` today – taking it as that.")
        rebuild = REBUILD_ALIAS[rebuild]
    if rebuild not in REBUILD:
        print(f"::error::Unknown rebuild “{args.rebuild}”. Known: {', '.join(REBUILD)}", file=sys.stderr)
        return 1
    for flag in REBUILD_FLAGS:
        values[flag] = "true" if flag in REBUILD[rebuild] else "false"
    # a region's "everything" mustn't claim photos it doesn't have
    if not args.mountain:
        for flag in (f for v in MOUNTAIN_REBUILDS for f in REBUILD[v]):
            values[flag] = "false"

    # a quick test always rebuilds everything; the real run's cache is safe –
    # its keys carry `dem_bboxkey`, which for a test is the test square's bbox
    if test_on:
        for flag in ("contours_rebuild", "rocks_rebuild", "terrain_rebuild"):
            values[flag] = "true"

    if not check_bool(values, "reuse_layers"):
        return 1
    # a test takes nothing finished, for the same reason
    if test_on and values["reuse_layers"] == "true":
        if "reuse_layers" in changed:
            print(
                "::notice::`reuse_layers=true` doesn't apply with the switch “test” "
                "on – a quick test always computes layers anew, so you don't "
                "tune on an old result."
            )
        values["reuse_layers"] = "false"

    lines = [f"opt_{k}={v}" for k, v in values.items()]
    if args.out:
        with open(args.out, "a") as f:
            f.write("\n".join(lines) + "\n")

    target = f"{MOUNTAINS} › {args.mountain}" if args.mountain else args.region or "no region"
    sha = os.environ.get("GITHUB_SHA", "")[:7]
    for k in changed:
        origin[k] = "command line"

    for k in skipped:
        origin[k] = "skipped for a country"

    def came_from(key):
        return origin.get(key, "worked out from the settings above")

    # what the run starts with, first on the run page, in sight after a failure too
    # an annotation once, from the run's first job; other jobs only log it
    gaps = photo_gaps(settings, args.mountain, values)
    known_photos = map_settings.aerial_sources(settings=settings)
    for season, missing in gaps.items():
        source = values[f"aerial_{season}"]
        text = gap_text(args.mountain, season, source, known_photos[source]["covers"], missing)
        print(f"::warning::{text}" if args.summary else text)

    skips = [skip_text(args.region, k, kids) for k in skipped]
    if lacking:
        skips.append(f"The rocks of {args.region} wait for those of {', '.join(lacking)}, then they are joined.")
    if rock_src == ROCK_FROM_REGIONS:
        skips.append(f"The rocks of {args.region} are joined from its {len(kids)} regions.")
    for text in skips:
        print(f"::notice::{text}" if args.summary else text)

    if args.summary:
        with open(args.summary, "a") as f:
            for text in skips:
                f.write(f"> [!NOTE]\n> {text}\n\n")
            for season, missing in gaps.items():
                source = values[f"aerial_{season}"]
                f.write(
                    "> [!WARNING]\n> "
                    + gap_text(args.mountain, season, source, known_photos[source]["covers"], missing)
                    + "\n\n"
                )
            f.write(
                f"## Settings of this run – {target}\n\n"
                f"From `{SETTINGS_NAME}`{f' at `{sha}`' if sha else ''}; "
                f"the most specific place wins.\n\n"
            )
            f.write("| setting | value | from |\n|---|---|---|\n")
            for k in sorted(values):
                where = came_from(k)
                where = where if where in ("defaults",) or k not in origin else f"**{where}**"
                f.write(f"| `{k}` | `{values[k] or '—'}` | {where} |\n")
            f.write("\n")

    print(f"Settings for {target} ({SETTINGS_NAME}):")
    for k in sorted(values):
        print(f"  {k:<22} {values[k] or '(empty)':<24} {came_from(k)}")
    if changed:
        print(f"\nChanged from the defaults: {', '.join(sorted(changed))}")
    if test_on:
        print(
            "Rebuild: EVERYTHING (a quick test always computes anew, so you don't "
            f"tune on an old cached result; it overrides `rebuild: {rebuild}`)"
        )
    elif rebuild != "nothing":
        print(f"Rebuild: {rebuild}")
    if values["reuse_layers"] == "true":
        print(
            "Finished layers: TAKEN – contours, rocks and hillshading already made "
            "with these settings aren't recomputed (`rebuild` recomputes them)"
        )
    else:
        print(
            "Finished layers: NOT TAKEN (`reuse_layers=false`) – contours, rocks and "
            "hillshading are recomputed as soon as the model store or the script "
            "drawing them changed"
        )
    if test_on or rebuild != "nothing":
        # what is NOT recomputed too – or "everything" promises more than it does
        print("  recomputed: " + ", ".join(f.replace("_rebuild", "") for f in REBUILD_FLAGS if values[f] == "true"))
        for what, how in REBUILD_OUTSIDE:
            print(f"  NOT recomputed: {what} – {how}")
    print(
        f"\nContours: {contour_src}   Rocks: {rock_src}   "
        f"Hillshading: {shading_src}   Trails: {values['trails']}   "
        f"Landscape features: {values['features']}   "
        f"Road network: {values['transport']}   "
        f"Boundaries: {values['boundaries']}   "
        f"Water: {values['water']}   "
        f"Railways: {values['rail']}   "
        f"Army & history: {values['history']}   "
        f"Geographical names: {values['names']}   "
        f"Ski & winter: {values['ski']}   "
        f"Settlements: {values['buildings']}"
    )
    print(
        "Quick test: "
        + (
            f"ON, terrain (contours, rocks, hillshading) only on "
            f"{values['test_km2']} km² in the middle of the cut-out; "
            f"the map stays the whole region and opens there"
            if test_on
            else "off – a real run"
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
