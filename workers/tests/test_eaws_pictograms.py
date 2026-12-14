"""Tests for workers/assets/eaws-pictograms.py on zips made in a temp dir, with no network."""

import contextlib
import hashlib
import io
import json
import re
import tempfile
import unittest
import unittest.mock
import zipfile
from pathlib import Path

from load import needs, needs_cmd, worker

eaws = worker("assets/eaws-pictograms.py")

ILLUSTRATOR = """<?xml version="1.0" encoding="utf-8"?>
<!-- Generator: Adobe Illustrator 16.0.0 -->
<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd" [
  <!ENTITY ns_ai "http://ns.adobe.com/AdobeIllustrator/10.0/">
]>
<svg version="1.1" id="Layer_1" xmlns:i="&ns_ai;" xmlns="http://www.w3.org/2000/svg" x="0px" y="0px"
  width="1000px" height="500px" viewBox="0 0 1000 500" enable-background="new 0 0 1000 500" xml:space="preserve">
<switch>
  <foreignObject requiredExtensions="&ns_ai;" x="0" y="0" width="1" height="1"><i:pgfRef/></foreignObject>
  <g i:extraneous="self">
    <path fill-rule="evenodd" clip-rule="evenodd" fill="#FFFFFF" d="M10.44,20.46c1.04,0,2.04,0,3.04,0z"/>
    <rect x="12.25" y="7.75" width="3.5" height="4.5" fill="#000"/>
  </g>
</switch>
<i:pgf id="adobe_illustrator_pgf">AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA</i:pgf>
</svg>
"""


def zip_of(files):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return data.getvalue()


def plain_svg(height=100):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 {height}"><path d="M0 0h10v10z"/></svg>'


def fixture_zips():
    """One zip per pinned URL, each holding the icons its real one does, every SVG the same."""
    svg = plain_svg()
    danger = ("1", "2", "3", "4-5")
    sets = {
        "Danger-Level-Dry-Snow": [f"Icon-Avalanche-Danger-Level-Dry-Snow-{n}-EAWS.svg" for n in danger]
        + ["Icon-Avalanche-Danger-Level-No-Rating-EAWS.svg"],
        "Danger-Level-Wet-Snow": [f"Icon-Avalanche-Danger-Level-Wet-Snow-{n}-EAWS.svg" for n in danger]
        + ["Icon-Avalanche-Danger-Level-No-Rating-EAWS.svg"],
        "Problems-Colour": [
            f"Icon-Avalanche-Problem-{p}-EAWS.svg"
            for p in ("New-Snow", "Wind-Slab", "Persistent-Weak-Layer", "Wet-Snow", "Gliding-Snow")
        ],
        "Problems-Grey": [
            f"Icon-Avalanche-Problem-{p}-Grey-EAWS.svg"
            for p in ("New-Snow", "Wind-Slab", "Persistent-Weak-Layer", "Wet-Snow", "Gliding-Snow")
        ],
        "Optional-Avalanche-Problems-Colour": [
            "Icon-Avalanche-Problem-Cornices.svg",
            "Icon-Avalanche-Problem-No-Distinct-Avalanche-Problem-EAWS.svg",
        ],
        "Optional-Avalanche-Problems-Grey": [
            "Icon-Avalanche-Problem-Cornices.svg",
            "Icon-Avalanche-Problem-No-Distinct-Avalanche-Problem-EAWS.svg",
        ],
    }
    made = {}
    for url in eaws.ZIPS:
        key = max((key for key in sets if url.endswith(f"-{key}-EAWS.zip")), key=len)
        files = {f"x/svg/{name}": svg for name in sets[key]}
        files["__MACOSX/x/svg/._junk.svg"] = "not an svg"
        made[url] = zip_of(files)
    return made


@contextlib.contextmanager
def pinned(zips):
    """`ZIPS` pinned to the fixtures' own sums for the test's length."""
    held = dict(eaws.ZIPS)
    eaws.ZIPS.clear()
    eaws.ZIPS.update({url: hashlib.sha256(data).hexdigest() for url, data in zips.items()})
    try:
        yield
    finally:
        eaws.ZIPS.clear()
        eaws.ZIPS.update(held)


class EAWSPictogramsTests(unittest.TestCase):
    # 4156 each file in the EAWS's zips takes the name maps-core's `AvalancheIcons` gives it
    def test_names_follow_the_core(self):
        wet = "2022/09/Icons-Avalanche-Danger-Level-Wet-Snow-EAWS.zip"
        dry = "2022/09/Icons-Avalanche-Danger-Level-Dry-Snow-EAWS.zip"
        grey = "2025/02/Icons-Optional-Avalanche-Problems-Grey-EAWS.zip"
        self.assertEqual(
            eaws.name_for(wet, "svg/Icon-Avalanche-Danger-Level-Wet-Snow-4-5-EAWS.svg"), "eaws-danger-wet-4-5"
        )
        self.assertEqual(eaws.name_for(dry, "Icon-Avalanche-Danger-Level-No-Rating-EAWS.svg"), "eaws-danger-no-rating")
        self.assertIsNone(eaws.name_for(wet, "Icon-Avalanche-Danger-Level-No-Rating-EAWS.svg"))
        self.assertEqual(eaws.name_for(grey, "Icon-Avalanche-Problem-Cornices.svg"), "eaws-problem-cornices-grey")
        self.assertEqual(
            eaws.name_for(
                "2022/11/Icons-Avalanche-Problems-Grey-EAWS.zip", "Icon-Avalanche-Problem-Wind-Slab-Grey-EAWS.svg"
            ),
            "eaws-problem-wind-slab-grey",
        )
        self.assertEqual(len(eaws.NAMES), 23)

    # 4156 Illustrator's private data and editor attributes go; the drawing stays, `HEIGHT` high
    def test_an_illustrator_file_keeps_only_its_drawing(self):
        svg = eaws.optimised(ILLUSTRATOR.encode())
        for gone in (
            "pgf",
            "foreignObject",
            "switch",
            "Illustrator",
            "enable-background",
            "Layer_1",
            "xml:space",
            "clip-rule",
            'x="0px"',
        ):
            self.assertNotIn(gone, svg)
        self.assertIn('viewBox="0 0 1000 500"', svg)
        self.assertIn('width="128" height="64"', svg)
        self.assertIn('x="12" y="8"', svg)
        self.assertIn('fill-rule="evenodd"', svg)

    # 681 TestFlight AIBB: the white sheet starting off the view goes; white inside it stays
    def test_the_white_sheet_behind_a_danger_level_goes(self):
        svg = eaws.optimised(
            b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
            b'<path fill="#FFFFFF" d="M-50 150h200v-200h-200z M10 10h5v5z"/>'
            b'<path fill="#FFFFFF" d="M40 20h10v10z"/><path d="M60 60h10v10z"/>'
            b'<path fill="#FFF" d="m130-10h5v5z"/><path fill="#fff" d="m100.2 60h-5v5z"/></svg>'
        )
        self.assertIn('d="m100.2 60', svg)
        self.assertNotIn("M-50", svg)
        self.assertNotIn("m130", svg)
        self.assertIn('fill="#FFFFFF" d="m40 20', svg)
        self.assertIn('d="m60 60', svg)

    # 681 every published danger level is see-through round its diamond
    def test_no_published_danger_level_keeps_its_sheet(self):
        for path in sorted((eaws.SET / "assets").glob("eaws-danger-*.svg")):
            root = eaws.ET.fromstring(path.read_text())  # noqa: S314
            view = [float(value) for value in root.get("viewBox").split()]
            with self.subTest(path.name):
                self.assertFalse(any(eaws.backdrop(child, view) for child in root))

    # 4156 the Cornices files have no viewBox, only their size in pixels
    def test_a_file_without_a_view_box_takes_its_size(self):
        svg = eaws.optimised(
            b'<svg xmlns="http://www.w3.org/2000/svg" width="600px" height="300"><path d="M0 0"/></svg>'
        )
        self.assertIn('viewBox="0 0 600 300"', svg)
        with self.assertRaises(eaws.RefusalError):
            eaws.optimised(b'<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0"/></svg>')

    # 4156 rounding each relative step bent the icons: the errors added up along a path
    def test_rounding_a_path_does_not_add_up(self):
        steps = "m0.4,0.4" + "l0.4,0.4" * 50
        ends = [int(value) for value in re.findall(r"-?\d+", eaws.rounded_path(steps, 0))]
        self.assertEqual((sum(ends[0::2]), sum(ends[1::2])), (20, 20))
        self.assertEqual(
            eaws.rounded_path("M1.26 2.24C3 4 5 6 7.04 8.06H10V0.5z", 1),
            "m 1.3 2.2 c 1.7 1.8 3.7 3.8 5.7 5.9 h 3 v -7.6 z",
        )
        self.assertEqual(eaws.rounded_path("M10 10l1 1 1 1zl1 1", 0), "m 10 10 l 1 1 l 1 1 z l 1 1")
        self.assertEqual(eaws.compact("m 1.3 2.2 c -1.7 .8 .5 .2"), "m1.3 2.2c-1.7.8.5.2")
        with self.assertRaises(eaws.RefusalError):
            eaws.rounded_path("M1 2 X3", 0)

    # 4156 one decimal at most, no trailing or leading zero
    def test_short_numbers(self):
        self.assertEqual(
            [eaws.short(v) for v in ("12.04", "0.26", "-0.04", "-0.56", "3")], ["12", ".3", "0", "-.6", "3"]
        )
        self.assertEqual(eaws.short("12.6", 0), "13")

    # 4156 a zip whose sum is not the pinned one is a new release to review, and nothing is written
    def test_a_changed_zip_is_refused(self):
        zips = fixture_zips()
        with pinned(zips):
            url = next(iter(zips))
            eaws.ZIPS[url] = "0" * 64
            with self.assertRaisesRegex(eaws.RefusalError, "not the pinned"):
                eaws.icons(lambda asked: zips[asked])

    # 4156 every name the core gives is in the zips, and they stay under the size budget
    def test_every_name_is_found_under_the_budget(self):
        zips = fixture_zips()
        with pinned(zips):
            found = eaws.icons(lambda asked: zips[asked])
            self.assertEqual(list(found), eaws.NAMES)
            short_zips = dict(zips)
            url = next(url for url in zips if "Problems-Grey" in url and "Optional" not in url)
            short_zips[url] = zip_of({"x/svg/Icon-Avalanche-Problem-Gliding-Snow-Grey-EAWS.svg": plain_svg()})
            eaws.ZIPS[url] = hashlib.sha256(short_zips[url]).hexdigest()
            with self.assertRaisesRegex(eaws.RefusalError, "eaws-problem-new-snow-grey"):
                eaws.icons(lambda asked: short_zips[asked])
        with (
            pinned(zips),
            unittest.mock.patch.object(eaws, "BUDGET", 10),
            self.assertRaisesRegex(eaws.RefusalError, "budget"),
        ):
            eaws.icons(lambda asked: zips[asked])

    # 660 the set carries each pictogram as SVG, PNG and WebP, the editor the SVGs and the credit
    @needs("PIL")
    @needs_cmd("rsvg-convert")
    def test_writes_the_set_and_the_editor_and_a_rerun_changes_nothing(self):
        zips = fixture_zips()
        with tempfile.TemporaryDirectory() as folder, pinned(zips):
            made, editor = Path(folder) / "eaws-pictograms.laysets", Path(folder) / "editor"
            runs = []
            with contextlib.redirect_stdout(io.StringIO()):
                for _ in range(2):
                    arguments = ["--out", str(made), "--mapeditor", str(editor)]
                    self.assertEqual(eaws.main(arguments, read=lambda url, _: zips[url]), 0)
                    runs.append({p.name: p.read_bytes() for p in made.rglob("*") if p.is_file()})
                self.assertEqual(eaws.main(["--check", "--out", str(made)]), 0)
            self.assertEqual(runs[0], runs[1])
            written = json.loads((made / "laysets.json").read_text())
            self.assertEqual(written["id"], "eaws-pictograms")
            self.assertEqual([asset["name"] for asset in written["assets"]], eaws.NAMES)
            dry = written["assets"][eaws.NAMES.index("eaws-danger-dry-3")]
            self.assertEqual([entry["format"] for entry in dry["files"]], ["svg", "png", "webp"])
            self.assertEqual((dry["width"], dry["height"]), (64, 64))
            self.assertEqual(dry["files"][1]["scale"], 3)
            from PIL import Image

            with Image.open(made / "assets/eaws-danger-dry-3.webp") as webp:
                self.assertEqual(webp.size, (192, 192))
            self.assertEqual(len(list((made / "assets").glob("*"))), 3 * 23)
            self.assertEqual(
                (editor / "public/eaws/eaws-danger-dry-3.svg").read_bytes(),
                (made / "assets/eaws-danger-dry-3.svg").read_bytes(),
            )
            self.assertIn("EAWS", (editor / "public/eaws/CREDIT.txt").read_text())

    # 660 the set's own SVGs redraw it, and a folder lacking one is refused before anything is written
    @needs("PIL")
    @needs_cmd("rsvg-convert")
    def test_redraws_from_the_sets_own_svgs(self):
        with tempfile.TemporaryDirectory() as folder:
            svgs, made = Path(folder) / "svgs", Path(folder) / "set.laysets"
            svgs.mkdir()
            for name in eaws.NAMES:
                (svgs / f"{name}.svg").write_text(plain_svg())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(eaws.main(["--svgs", str(svgs), "--out", str(made)]), 0)
                before = (made / "laysets.json").read_bytes()
                self.assertEqual(eaws.main(["--svgs", str(made / "assets"), "--out", str(made)]), 0)
            self.assertEqual((made / "laysets.json").read_bytes(), before)
            (svgs / "eaws-problem-cornices.svg").unlink()
            with contextlib.redirect_stderr(io.StringIO()) as said:
                self.assertEqual(eaws.main(["--svgs", str(svgs), "--out", str(Path(folder) / "other")]), 1)
            self.assertIn("eaws-problem-cornices.svg", said.getvalue())
            self.assertFalse((Path(folder) / "other").exists())

    # 660 a set whose file is missing, changed, unnamed or lacks a format fails the check
    def test_check_names_what_differs(self):
        with tempfile.TemporaryDirectory() as folder:
            made = Path(folder)
            (made / "assets").mkdir()
            assets = []
            for name in eaws.NAMES:
                files = []
                for suffix in ("svg", "png", "webp"):
                    body = f"{name}.{suffix}".encode()
                    (made / "assets" / f"{name}.{suffix}").write_bytes(body)
                    files.append(eaws.file_entry(f"assets/{name}.{suffix}", body, None if suffix == "svg" else 3))
                assets.append({"name": name, "files": files})
            (made / "laysets.json").write_text(json.dumps(eaws.manifest(assets)))
            self.assertEqual(eaws.problems(made), [])
            (made / "assets/eaws-danger-dry-1.png").write_bytes(b"changed")
            (made / "assets/eaws-danger-wet-1.svg").unlink()
            (made / "assets/stray.png").write_bytes(b"x")
            assets[0]["files"].pop()
            (made / "laysets.json").write_text(json.dumps(eaws.manifest(assets)))
            found = "\n".join(eaws.problems(made))
            self.assertIn("eaws-danger-dry-1: has png, svg", found)
            self.assertIn("assets/eaws-danger-dry-1.png: missing, or not the bytes", found)
            self.assertIn("assets/eaws-danger-wet-1.svg: missing", found)
            self.assertIn("assets/stray.png: in no asset", found)
            self.assertIn("assets/eaws-danger-dry-1.webp: in no asset", found)
            (made / "laysets.json").write_text("{")
            self.assertRegex(eaws.problems(made)[0], "^laysets.json: ")

    # 660 the published set holds every pictogram as its laysets.json says
    def test_the_published_set_is_whole(self):
        self.assertEqual(eaws.problems(), [])


if __name__ == "__main__":
    unittest.main()
