#!/usr/bin/env python3
"""`config/map-settings.json` resolves for every map a form can build, and no form goes around it."""

import importlib.util
import json
import sys

import yaml

SETTINGS = "config/map-settings.json"
OPTIONS_PY = "workers/plan/options.py"
REGION_WF = ".github/workflows/build-map-region.yml"
MOUNTAIN_WF = ".github/workflows/mountain.yml"
STATE_WF = ".github/workflows/build-map-state.yml"
# the forms that build from the settings; what they may still ask
FORMS = {
    REGION_WF: {"region", "area", "test", "rebuild", "publish_pages"},
    ".github/workflows/regenerate-region.yml": {"region", "what", "test"},
    STATE_WF: {"country", "test", "rebuild", "continuation"},
    ".github/workflows/regenerate-state.yml": {"country", "what", "test", "continuation"},
    MOUNTAIN_WF: {"mountain", "test", "rebuild"},
}
SEASONS = ("summer", "winter")
REGION_LEVEL = 4

bad = 0


def error(path, text):
    global bad
    bad += 1
    print(f"::error file={path}::{text}")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def form(path):
    with open(path, encoding="utf-8") as f:
        d = yaml.safe_load(f)
    on = d[[k for k in d if k is True or k == "on"][0]]
    return (on.get("workflow_dispatch") or {}).get("inputs") or {}


spec = importlib.util.spec_from_file_location("plan_options", OPTIONS_PY)
opts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(opts)

settings = load(SETTINGS)
regions = settings.get("regions") or {}
areas = {k for k in settings.get("areas") or {} if not k.startswith("_")}
dem = {
    k: v.get("for", []) for k, v in ((settings.get("sources") or {}).get("dem") or {}).items() if not k.startswith("_")
}
credits = {k for k in settings.get("credits") or {} if not k.startswith("_")}
maps = settings.get("maps") or {}
ranges = {k: v for k, v in ((maps.get(opts.MOUNTAINS) or {}).get("ranges") or {}).items() if not k.startswith("_")}
ranges_known = list(ranges)
aerial = (settings.get("sources") or {}).get("aerial") or {}

# 1. defaults name every setting there is, and nothing else
defaults = settings.get("defaults") or {}
for k in sorted(set(opts.DESCRIPTIONS) - set(defaults)):
    error(SETTINGS, f"`defaults` lacks `{k}` – {OPTIONS_PY} knows it, so every map needs a value.")
for k in sorted(set(defaults) - set(opts.DESCRIPTIONS)):
    error(SETTINGS, f"`defaults.{k}` isn't a setting {OPTIONS_PY} knows – nobody reads it.")

# 2. every level is a real place
for key, node in maps.items():
    if key == opts.MOUNTAINS:
        if key in regions:
            error(SETTINGS, f"`{key}` is a key of `regions`, but it is the mountain category.")
        # a range is a place too: a cut-out, the countries it lies in, its OSM extracts
        for r, entry in ranges.items():
            if entry.get("area") not in areas:
                error(SETTINGS, f"Range `{r}`: `area` {entry.get('area')!r} isn't in `areas`.")
            if not entry.get("countries") or not entry.get("osm"):
                error(SETTINGS, f"Range `{r}` names no `countries` or `osm` extracts.")
            home = (node.get("countries") or {}).get(entry.get("country"))
            if home is None:
                error(SETTINGS, f"Range `{r}`: `country` {entry.get('country')!r} isn't in `maps.mountains.countries`.")
            elif home.get("iso") not in (entry.get("countries") or []):
                error(SETTINGS, f"Range `{r}`: its country's `iso` {home.get('iso')!r} isn't among its `countries`.")
        for c, home in (node.get("countries") or {}).items():
            if not home.get("name") or not home.get("iso"):
                error(SETTINGS, f"`maps.mountains.countries.{c}` needs a `name` and an `iso`.")
        continue
    if key not in regions or (regions[key].get("country") or key) != key:
        error(SETTINGS, f"`maps.{key}` isn't a country of `regions`.")
        continue
    for r in node.get("regions") or {}:
        if r not in regions or regions[r].get("country") != key or r == key:
            error(SETTINGS, f"`maps.{key}.regions.{r}` isn't a region of {key} in `regions`.")

# 3. a country a form builds has its own entry, or it quietly gets Slovakia's model
built = set(form(STATE_WF).get("country", {}).get("options") or []) - {"all"}
built |= {
    regions[r].get("country") or r for r in form(REGION_WF).get("region", {}).get("options") or [] if r in regions
}
for country in sorted(built - set(maps)):
    error(
        SETTINGS,
        f"Country `{country}` is built by a form but has no `maps.{country}` – "
        f"say what model covers it, even if it is `none`.",
    )

# 4. every source a level picks exists and fits its layer
allowed = {
    "contour_source": [opts.NONE] + [k for k, f in dem.items() if "contours" in f],
    "rock_source": [opts.NONE, opts.ROCK_FROM_SHADING] + [k for k, f in dem.items() if "rocks" in f],
    "shading_source": [opts.NONE] + [k for k, f in dem.items() if "shading" in f],
    "dem_fill": [opts.NONE, *dem],
}
for key, src in aerial.items():
    if src.get("season") not in SEASONS:
        error(SETTINGS, f"Aerial source `{key}` has season {src.get('season')!r}, not one of {SEASONS}.")
    drive = src.get("drive")
    if bool(src.get("url")) == bool(drive):
        error(SETTINGS, f"Aerial source `{key}` needs a `url` or a `drive` path, one of them.")
    if drive and not (isinstance(drive, list) and all(isinstance(p, str) and p for p in drive)):
        error(SETTINGS, f"Aerial source `{key}` has `drive` {drive!r}, not a list of folder names.")
    for field in ("zips", "pipeline"):
        listed = src.get(field, [])
        if not isinstance(listed, list) or not all(isinstance(v, str) and v for v in listed):
            error(SETTINGS, f"Aerial source `{key}` has `{field}` {listed!r}, not a list of texts.")
        elif listed and not drive:
            error(SETTINGS, f"Aerial source `{key}` has `{field}`, which only a source on `drive` reads.")
    if not src.get("credits"):
        error(SETTINGS, f"Aerial source `{key}` names no `credits` – the photos' authors.")
    for c in src.get("credits") or []:
        if c not in credits:
            error(SETTINGS, f"Aerial source `{key}` credits `{c}`, which isn't in `credits`.")


def check_level(where, part):
    for k, v in part.items():
        if k in allowed and v not in allowed[k]:
            error(SETTINGS, f"`{where}`: `{k}: {v}` – known: {', '.join(allowed[k])}.")
        season = k.removeprefix("aerial_")
        if season in SEASONS and v and (v not in aerial or aerial[v].get("season") != season):
            error(SETTINGS, f"`{where}`: `{k}: {v}` isn't a {season} source of `sources.aerial`.")


check_level("defaults", defaults)
for key, node in maps.items():
    check_level(f"maps.{key}", node.get("settings") or {})
    for sub, entry in {**(node.get("regions") or {}), **(node.get("ranges") or {})}.items():
        check_level(f"maps.{key}.{sub}", entry.get("settings") or {})

# 5. every map a form offers resolves
for r in form(REGION_WF).get("region", {}).get("options") or []:
    try:
        opts.resolve(settings, regions, region=r)
    except opts.SettingsError as exc:
        error(SETTINGS, f"Region `{r}`: {exc}")
offered = form(MOUNTAIN_WF).get("mountain", {}).get("options") or []
if offered[-1:] != ["all"] or sorted(offered[:-1]) != sorted(ranges_known):
    error(MOUNTAIN_WF, f"The `mountain` choice is {offered}, `maps.mountains.ranges` has {ranges_known}, then `all`.")
for r in ranges_known:
    try:
        opts.resolve(settings, regions, mountain=r)
    except opts.SettingsError as exc:
        error(SETTINGS, f"Range `{r}`: {exc}")

# 6. a form asks what to build, never a setting – or the run and the file disagree
for path, may in FORMS.items():
    for name in form(path):
        if name not in may:
            error(
                path,
                f"Input `{name}`: a setting goes into {SETTINGS}, not the form (it may ask {', '.join(sorted(may))}).",
            )

print(f"map settings: {bad} errors ({len(maps)} categories, {len(ranges_known)} ranges, {len(aerial)} aerial sources)")
sys.exit(1 if bad else 0)
