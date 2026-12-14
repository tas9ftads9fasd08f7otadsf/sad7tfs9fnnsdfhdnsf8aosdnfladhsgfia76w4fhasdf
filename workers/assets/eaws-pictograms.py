#!/usr/bin/env python3
"""Publishes the EAWS's avalanche pictograms as the layer asset set assets/eaws-pictograms.laysets.

    workers/assets/eaws-pictograms.py [--zips DIR | --svgs DIR] [--mapeditor DIR]
    workers/assets/eaws-pictograms.py --check

Each zip is fetched from avalanches.org's downloads by URL and checked against its sha256, so a
new release of the pictograms is a reviewed change here. The SVGs lose Illustrator's private data
and editor attributes and are rounded to what shows at their size, under 250 KB together; each is
drawn once more as PNG and lossless WebP for readers that draw no SVG. `--svgs` takes SVGs
already made instead of the zips (the set's own to redraw the bitmaps), `--mapeditor` writes the
SVGs into the web editor's public/eaws/ too, and `--check` fails a set that differs from its
laysets.json or lacks a pictogram.
"""

import argparse
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SET = ROOT / "assets" / "eaws-pictograms.laysets"
SCHEMA = "https://raw.githubusercontent.com/skifahrer/schemas/master/schema/v1/laysets.schema.json"
EDITOR_FOLDER = Path("public") / "eaws"
DOWNLOADS = "https://www.avalanches.org/wp-content/uploads/"
SVG = "http://www.w3.org/2000/svg"
XLINK = "http://www.w3.org/1999/xlink"
HEIGHT = 64
# the app's badge is 26 pt and its card 64 pt, so 3x covers both on any screen
SCALE = 3
FINE = 500
BUDGET = 250_000
CREDIT = "Avalanche icons: EAWS - European Avalanche Warning Services (avalanches.org), Creative Commons."

# each zip by its path under DOWNLOADS, then its sha256
PINNED = """
2022/09/Icons-Avalanche-Danger-Level-Dry-Snow-EAWS.zip
    f20005516ac561f467860260eb54984260db62920cd57ddb8a1b51913fc8da21
2022/09/Icons-Avalanche-Danger-Level-Wet-Snow-EAWS.zip
    cc1b168baa21f86461aa587e8abd27896cf39dc87aad4bbec20481b05b21e1d9
2022/11/Icons-Avalanche-Problems-Colour-EAWS.zip
    738a24afcf13fcf3317bfd51eb5a0e1773b6955ae742632f3f3c92d18ce62de7
2022/11/Icons-Avalanche-Problems-Grey-EAWS.zip
    9641b8a48ab2f3ffc9eb0cdf0364ec9533bcf7d3f5d55063cfb2bba6219cd662
2025/02/Icons-Optional-Avalanche-Problems-Colour-EAWS.zip
    91a80448efc3585832e729ed3fbbf385dc9107e75eb04b5baafadded3b903fc8
2025/02/Icons-Optional-Avalanche-Problems-Grey-EAWS.zip
    766366f16a9c2628adb6ea59ef8e20f651cca8c9b969c4b4b32b22d33451080d
"""
# python 3.9 on a Mac has no zip(strict=)
if len(PINNED.split()) % 2:
    raise SystemExit("each pinned zip needs its sha256")
ZIPS = dict(zip(PINNED.split()[0::2], PINNED.split()[1::2]))

# the names maps-core's `AvalancheIcons.all` gives, which the set and the editor must both carry
NAMES = [
    *(f"eaws-danger-{kind}-{level}" for kind in ("dry", "wet") for level in ("1", "2", "3", "4-5")),
    "eaws-danger-no-rating",
    *(
        f"eaws-problem-{problem}{grey}"
        for problem in (
            "new-snow",
            "wind-slab",
            "persistent-weak-layer",
            "wet-snow",
            "gliding-snow",
            "cornices",
            "no-distinct-avalanche-problem",
        )
        for grey in ("", "-grey")
    ),
]

DROPPED_ATTRIBUTES = {"enable-background", "id", "version", "{http://www.w3.org/XML/1998/namespace}space"}
ROOT_ONLY = {"x", "y"}
WHITE = {"#fff", "#ffffff", "white"}
# a matrix's scale and a gradient's stops are fractions, which one decimal would bend
FRACTIONS = {"transform", "offset"}
NUMBERED = {
    "d",
    "points",
    "transform",
    "x1",
    "x2",
    "y1",
    "y2",
    "cx",
    "cy",
    "r",
    "rx",
    "ry",
    "width",
    "height",
    "x",
    "y",
    "stroke-width",
    "offset",
}
NUMBER = re.compile(r"-?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?")


class RefusalError(Exception):
    """A reason nothing was written."""


def name_for(zip_name, file_name):
    """The core's name for an icon in a zip, or None for one the app does not show."""
    stem = Path(file_name).stem.removeprefix("Icon-Avalanche-").removesuffix("-EAWS")
    grey = "Grey" in zip_name
    if stem.startswith("Danger-Level-"):
        level = stem.removeprefix("Danger-Level-")
        if level == "No-Rating":
            return None if "Wet" in zip_name else "eaws-danger-no-rating"
        kind, _, number = level.partition("-Snow-")
        return f"eaws-danger-{kind.lower()}-{number}"
    if stem.startswith("Problem-"):
        problem = stem.removeprefix("Problem-").removesuffix("-Grey").lower()
        return f"eaws-problem-{problem}{'-grey' if grey else ''}"
    return None


def short(number, decimals=1):
    """At most `decimals`, no trailing zero, no leading zero: `12.0` is `12`, `0.26` is `.3`."""
    value = round(float(number), decimals)
    written = f"{value:.{decimals}f}".rstrip("0").rstrip(".") if decimals else f"{value:.0f}"
    if written in ("-0", ""):
        return "0"
    return written.replace("0.", ".", 1) if written.startswith(("0.", "-0.")) else written


def rounded(text, decimals=1):
    return NUMBER.sub(lambda match: short(match.group(), decimals), text)


def decimals_for(height):
    """A box `FINE` units high or more is drawn finer than a tenth of a point with whole units."""
    return 0 if height >= FINE else 1


ARITY = {"m": 2, "l": 2, "h": 1, "v": 1, "c": 6, "s": 4, "q": 4, "t": 2, "a": 7, "z": 0}
PATH_TOKEN = re.compile(r"[A-Za-z]|" + NUMBER.pattern)


def rounded_path(path, decimals):
    """Path data whose ends are rounded where they are, then written as steps between them.

    Rounding each relative step instead adds the errors up along the path, which bends its shapes.
    """
    tokens = PATH_TOKEN.findall(path)
    exact, placed, start, placed_start = [0.0, 0.0], [0.0, 0.0], [0.0, 0.0], [0.0, 0.0]
    written, at, command = [], 0, None
    while at < len(tokens):
        if tokens[at].isalpha():
            command = tokens[at]
            at += 1
        if command is None or command.lower() not in ARITY:
            raise RefusalError(f"a path this tool cannot read: {path[:40]}")
        lower = command.lower()
        relative = command.islower()
        count = ARITY[lower]
        values = [float(token) for token in tokens[at : at + count]]
        at += count
        if len(values) < count:
            raise RefusalError(f"a path step lacks numbers: {path[:40]}")
        if lower == "z":
            exact[:], placed[:] = start, placed_start
            written.append("z")
            command = None if at >= len(tokens) or tokens[at].isalpha() else "l"
            continue
        step = _step(lower, values, exact=exact, relative=relative, decimals=decimals, placed=placed)
        written.append(lower + " " + " ".join(step))
        if lower == "m":
            start[:], placed_start[:] = exact, placed
            command = "l" if relative else "L"
    return " ".join(written)


def _step(lower, values, *, exact, relative, decimals, placed):
    """One step's numbers from the placed point, moving `exact` and `placed` to its end."""

    def point(x, y):
        ax, ay = (exact[0] + x, exact[1] + y) if relative else (x, y)
        return round(ax, decimals), round(ay, decimals), ax, ay

    if lower in ("h", "v"):
        axis = 0 if lower == "h" else 1
        end = exact[axis] + values[0] if relative else values[0]
        rounded_end = round(end, decimals)
        number = short(rounded_end - placed[axis], decimals)
        exact[axis], placed[axis] = end, rounded_end
        return [number]
    numbers = []
    if lower == "a":
        numbers = [
            short(values[0], decimals),
            short(values[1], decimals),
            short(values[2], 1),
            str(int(values[3])),
            str(int(values[4])),
        ]
        pairs = [values[5:7]]
    else:
        pairs = [values[index : index + 2] for index in range(0, len(values), 2)]
    end = None
    for x, y in pairs:
        px, py, ax, ay = point(x, y)
        numbers += [short(px - placed[0], decimals), short(py - placed[1], decimals)]
        end = (px, py, ax, ay)
    placed[:] = end[:2]
    exact[:] = end[2:]
    return numbers


def compact(path):
    """Path data with only the separators it needs: none before a minus or a leading dot."""
    path = re.sub(r"\s*,\s*|\s+", " ", path.strip())
    path = re.sub(r" ?([A-Za-z]) ?", r"\1", path)
    path = re.sub(r" (?=-)", "", path)
    return re.sub(r"(\.\d+) (?=\.)", r"\1", path)


def local(tag):
    return tag.rsplit("}", 1)[-1]


def is_svg(element):
    return element.tag.startswith(f"{{{SVG}}}")


def flattened(element):
    """The children an element keeps: Illustrator's own dropped, its switch and bare groups unwrapped."""
    kept = []
    for child in element:
        if not isinstance(child.tag, str) or not is_svg(child) or local(child.tag) in ("foreignObject", "metadata"):
            continue
        if local(child.tag) == "switch" or (local(child.tag) == "g" and not plain_attributes(child)):
            kept += flattened(child)
            continue
        child[:] = flattened(child)
        kept.append(child)
    return kept


def plain_attributes(element):
    return {
        key: value
        for key, value in element.attrib.items()
        if key.startswith(f"{{{XLINK}}}") or (not key.startswith("{") and key not in DROPPED_ATTRIBUTES)
    }


def tidy(element, decimals=1):
    attributes = plain_attributes(element)
    if local(element.tag) != "svg" and "clip-rule" in attributes and not inside_clip(element):
        del attributes["clip-rule"]
    element.attrib.clear()
    for key, value in attributes.items():
        places = max(decimals, 3) if key in FRACTIONS else decimals
        written = rounded(value, places) if key in NUMBERED else " ".join(value.split())
        element.set(key, compact(rounded_path(value, decimals)) if key == "d" else written)
    element.text = element.tail = None
    for child in element:
        tidy(child, decimals)


def inside_clip(element):
    return local(element.tag) == "clipPath"


def backdrop(element, view):
    """Whether a path is the white sheet the danger levels are cut from, starting off the view."""
    if local(element.tag) != "path" or element.get("fill", "").lower() not in WHITE:
        return False
    start = NUMBER.findall(element.get("d", ""))[:2]
    if len(start) < 2:
        return False
    x, y = (float(value) for value in start)
    # a shape of the drawing may start on the edge, so only far off it counts
    left, top, width, height = view[0] - view[2] / 10, view[1] - view[3] / 10, view[2] * 1.2, view[3] * 1.2
    return not (left <= x <= left + width and top <= y <= top + height)


def optimised(svg):
    """The icon as the app and the browser draw it: its drawing only, `HEIGHT` high, rounded."""
    # the zips are pinned by sha256, so their SVGs are no stranger's
    root = ET.fromstring(svg)  # noqa: S314
    if not is_svg(root):
        raise RefusalError("not an SVG")
    view = [float(value) for value in root.get("viewBox", "").replace(",", " ").split()]
    if not view and NUMBER.fullmatch(size(root, "width")) and NUMBER.fullmatch(size(root, "height")):
        view = [0, 0, float(size(root, "width")), float(size(root, "height"))]
    if len(view) != 4 or view[3] <= 0:
        raise RefusalError("an SVG without a viewBox")
    # the app draws the icon over the map, where a white sheet hides it (TestFlight AIBB)
    root[:] = [child for child in flattened(root) if not backdrop(child, view)]
    for key in ROOT_ONLY:
        root.attrib.pop(key, None)
    tidy(root, decimals_for(view[3]))
    for key in ("width", "height"):
        root.attrib.pop(key, None)
    root.set("viewBox", " ".join(short(value) for value in view))
    root.set("width", short(HEIGHT * view[2] / view[3]))
    root.set("height", str(HEIGHT))
    ET.register_namespace("", SVG)
    ET.register_namespace("xlink", XLINK)
    return ET.tostring(root, encoding="unicode", short_empty_elements=True) + "\n"


def size(root, key):
    return root.get(key, "").strip().removesuffix("px")


def checked(data, url):
    expected = ZIPS[url]
    found = hashlib.sha256(data).hexdigest()
    if found != expected:
        raise RefusalError(f"{url} is {found}, not the pinned {expected}: review the new icons, then pin it")
    return data


def fetched(url, zips=None):
    if zips is not None:
        return (Path(zips) / Path(url).name).read_bytes()
    with urllib.request.urlopen(DOWNLOADS + url, timeout=120) as answer:
        return answer.read()


def icons(read=fetched):
    """Every icon by the core's name, from the pinned zips."""
    found = {}
    for url in ZIPS:
        archive = zipfile.ZipFile(io.BytesIO(checked(read(url), url)))
        for member in archive.namelist():
            if member.startswith("__MACOSX/") or not member.endswith(".svg"):
                continue
            name = name_for(url, member)
            if name is not None:
                found[name] = optimised(archive.read(member))
    missing = [name for name in NAMES if name not in found]
    if missing:
        raise RefusalError(f"the zips lack {', '.join(missing)}")
    size = sum(len(svg.encode()) for name, svg in found.items() if name in NAMES)
    if size > BUDGET:
        raise RefusalError(f"the icons are {size} bytes, over the {BUDGET} budget")
    return {name: found[name] for name in NAMES}


def drawn(svg, height):
    """The SVG as a PNG `height` pixels high, by librsvg as the road signs' sprite is drawn."""
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "in.svg"
        source.write_text(svg)
        done = subprocess.run(
            ["rsvg-convert", "--height", str(height), "--keep-aspect-ratio", str(source)], capture_output=True
        )
    if done.returncode:
        raise RefusalError(f"rsvg-convert failed: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout


def bitmaps(png):
    """The drawn PNG, packed small, and the same pixels as lossless WebP."""
    from PIL import Image

    image = Image.open(io.BytesIO(png))
    image.load()
    packed, webp = io.BytesIO(), io.BytesIO()
    image.save(packed, format="PNG", optimize=True)
    image.save(webp, format="WEBP", lossless=True, quality=100, method=6)
    return packed.getvalue(), webp.getvalue(), image.size


def file_entry(path, body, scale=None):
    entry = {"file": path, "format": Path(path).suffix.removeprefix(".")}
    if scale:
        entry["scale"] = scale
    return entry | {"sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)}


def manifest(assets):
    return {
        "$schema": SCHEMA,
        "version": 1,
        "id": "eaws-pictograms",
        "name": "EAWS avalanche pictograms",
        "names": {"sk": "Lavínové piktogramy EAWS", "de": "EAWS-Lawinenpiktogramme"},
        "credit": CREDIT,
        "licence": "Creative Commons",
        "homepage": "https://www.avalanches.org/downloads/",
        "assets": assets,
    }


def write_set(found, folder=None):
    """The set's folder from scratch: each SVG, its PNG and WebP, then laysets.json naming them."""
    folder = folder or SET
    pictures = folder / "assets"
    if pictures.exists():
        shutil.rmtree(pictures)
    pictures.mkdir(parents=True)
    assets = []
    for name, svg in found.items():
        png, webp, (width, height) = bitmaps(drawn(svg, HEIGHT * SCALE))
        files = []
        for suffix, body, scale in (("svg", svg.encode(), None), ("png", png, SCALE), ("webp", webp, SCALE)):
            (pictures / f"{name}.{suffix}").write_bytes(body)
            files.append(file_entry(f"assets/{name}.{suffix}", body, scale))
        points = (round(width / SCALE), round(height / SCALE))
        assets.append({"name": name, "width": points[0], "height": points[1], "files": files})
    text = json.dumps(manifest(assets), indent=2, ensure_ascii=False) + "\n"
    (folder / "laysets.json").write_text(text, encoding="utf-8")


def problems(folder=None):
    """What is wrong with a written set: a missing name or format, a file not as laysets.json says."""
    folder = folder or SET
    try:
        written = json.loads((folder / "laysets.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return [f"laysets.json: {error}"]
    found = []
    by_name = {asset["name"]: asset for asset in written.get("assets", [])}
    for name in NAMES:
        formats = {entry["format"] for entry in by_name.get(name, {}).get("files", [])}
        if formats != {"svg", "png", "webp"}:
            found.append(f"{name}: has {', '.join(sorted(formats)) or 'nothing'}, not svg, png and webp")
    named = set()
    for asset in by_name.values():
        for entry in asset["files"]:
            named.add(entry["file"])
            path = folder / entry["file"]
            body = path.read_bytes() if path.is_file() else b""
            if len(body) != entry["bytes"] or hashlib.sha256(body).hexdigest() != entry["sha256"]:
                found.append(f"{entry['file']}: missing, or not the bytes laysets.json says")
    for path in sorted((folder / "assets").glob("*")):
        if f"assets/{path.name}" not in named:
            found.append(f"assets/{path.name}: in no asset of laysets.json")
    if [asset["name"] for asset in written.get("assets", [])] != NAMES:
        found.append("laysets.json: the assets are not the core's names in order")
    return found


def svgs(folder):
    """SVGs already optimised, by the core's names, from a folder."""
    found = {}
    for name in NAMES:
        path = Path(folder) / f"{name}.svg"
        if not path.is_file():
            raise RefusalError(f"{folder} lacks {name}.svg")
        found[name] = path.read_text()
    return found


def write_editor(found, editor):
    folder = Path(editor) / EDITOR_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    for name, svg in found.items():
        (folder / f"{name}.svg").write_text(svg)
    (folder / "CREDIT.txt").write_text(CREDIT + "\n")


def main(argv=None, read=fetched):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mapeditor", help="a mapeditor-fe checkout, whose public/eaws/ is written too")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--zips", help="a folder holding the zips already downloaded")
    source.add_argument("--svgs", help="a folder of SVGs already optimised, the set's assets/ to redraw it")
    parser.add_argument("--check", action="store_true", help="only check the published set")
    parser.add_argument("--out", type=Path, help="the set's folder, if not assets/eaws-pictograms.laysets")
    args = parser.parse_args(argv)
    if args.check:
        found = problems(args.out)
        for line in found:
            print(f"✘ {line}", file=sys.stderr)
        print("✘ run workers/assets/eaws-pictograms.py" if found else f"✔ {len(NAMES)} pictograms as laysets.json says")
        return 1 if found else 0
    try:
        found = svgs(args.svgs) if args.svgs else icons(lambda url: read(url, args.zips))
        write_set(found, args.out)
    except (RefusalError, OSError, zipfile.BadZipFile, ET.ParseError) as refusal:
        print(f"✘ {refusal}", file=sys.stderr)
        return 1
    if args.mapeditor:
        write_editor(found, args.mapeditor)
    size = sum(len(svg.encode()) for svg in found.values())
    print(f"✔ {len(found)} pictograms, {size} bytes of SVG")
    return 0


if __name__ == "__main__":
    sys.exit(main())
