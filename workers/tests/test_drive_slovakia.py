import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout

import rangeserver
from load import needs, needs_cmd, worker

sk = worker("drive/slovakia.py", name="drive_slovakia")
raw = worker("drive/raw.py", name="drive_raw")

BLOCK = "SK_ORTHO_20cm_W460_S1180.tif"


def world(west, north, res=0.2):
    """A world file, which gives the middle of the first pixel."""
    return "\n".join(str(v) for v in (res, 0.0, 0.0, -res, west + res / 2, north - res / 2)).encode()


def archive(members):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("orto/", b"")
        z.writestr("orto/_INFO.txt", b"about")
        for name, data in members.items():
            z.writestr(f"orto/{name}", data)
    return buf.getvalue()


def sheet(name, west, north, photo=b"photo"):
    return {f"{name}.tfw": world(west, north), f"{name}.tif": photo + name.encode()}


class Net:
    def __init__(self):
        self.cmds, self.lines = [], []

    def log(self, line):
        self.lines.append(line)

    def run(self, cmd):
        self.cmds.append(cmd)
        with open(cmd[-1], "w", encoding="utf-8"):
            pass
        return ""


class Zips(unittest.TestCase):
    """The state's archives on a server that answers Range."""

    def setUp(self):
        self.work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.work)

    def serve(self, *archives):
        blobs = {f"/{i}.zip": archive(members) for i, members in enumerate(archives)}
        server, base = rangeserver.serve(blobs)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return [base + path for path in blobs]

    def listing(self, *archives):
        return sk.sheets(self.serve(*archives))


class Sheets(Zips):
    def test_a_towns_sheets_are_placed_by_one_world_file(self):
        # 829 10 000 world files a run would be 10 000 requests; the names step west and south
        read = []
        members = {
            **sheet("ZILINA_0-0", -427_500, -1_160_000),
            **sheet("ZILINA_7-5", -445_000, -1_170_000),
            **sheet("ZILINA_9-9", -450_000, -1_178_000),
        }

        class Remote(sk.zips.RemoteZip):
            def head(self, entry, want=65536):
                read.append(entry["name"])
                return super().head(entry, want)

        _archives, found = sk.sheets(self.serve(members), Remote)
        self.assertEqual(
            {s.name: s.cell for s in found},
            {
                "ZILINA_0-0.tif": (-427_500, -1_162_000),
                "ZILINA_7-5.tif": (-445_000, -1_172_000),
                "ZILINA_9-9.tif": (-450_000, -1_180_000),
            },
        )
        self.assertEqual(read, ["orto/ZILINA_0-0.tfw"])

    def test_an_eleventh_cell_is_read_not_reckoned(self):
        # 829 LENDAK_0-10 lies north of its map, JESENSKE_5-10 south, and both are numbered 10
        members = {
            **sheet("LENDAK_0-0", -327_500, -1_160_000),
            **sheet("LENDAK_0-10", -327_500, -1_158_000),
            **sheet("JESENSKE_5-9", -340_000, -1_298_000),
            **sheet("JESENSKE_5-10", -340_000, -1_300_000),
        }
        cells = {s.name: s.cell for s in self.listing(members)[1]}
        self.assertEqual(cells["LENDAK_0-10.tif"], (-327_500, -1_160_000))
        self.assertEqual(cells["LENDAK_0-0.tif"], (-327_500, -1_162_000))
        self.assertEqual(cells["JESENSKE_5-10.tif"], (-340_000, -1_302_000))

    def test_a_town_of_eleventh_cells_alone_is_placed(self):
        # 829 no other sheet of its map is needed
        found = self.listing(sheet("A_10-3", -500_000, -1_200_000))[1]
        self.assertEqual(found[0].cell, (-500_000, -1_202_000))

    def test_a_sheet_cut_at_the_border_keeps_its_cell(self):
        # 829 BABIA_HORA_4-6 starts 397.6 m below its cell's edge
        self.assertEqual(sk.corner(world(-387_500, -1_132_397.6).decode()), (-387_500, -1_132_397.6))
        self.assertEqual(sk.cell_at(-387_500, -1_132_397.6), (-387_500, -1_134_000))
        self.assertEqual(sk.cell_at(-387_100, -1_132_000), (-387_500, -1_134_000))

    def test_a_world_file_with_decimal_commas_is_read(self):
        # 830 the 2017–2019 cycle writes `0,2500000000`, which stopped its listing
        tfw = world(-385_000, -1_136_000, 0.25).decode().replace(".", ",")
        self.assertEqual(sk.corner(tfw), (-385_000, -1_136_000))
        found = self.listing({"A_0-0.tif": b"photo", "A_0-0.tfw": tfw.encode()})[1]
        self.assertEqual(found[0].cell, (-385_000, -1_138_000))

    def test_an_unpacked_world_file_has_decimal_points(self):
        # 830 gdal is given the world file with points, whatever the zip wrote
        tfw = world(-442_500, -1_160_000).decode().replace(".", ",").encode()
        archives, found = self.listing({"A_0-0.tif": b"photo", "A_0-0.tfw": tfw})
        path = sk.unpack(archives[0], found[0], self.work)
        with open(path[: -len("tif")] + "tfw", "rb") as f:
            self.assertNotIn(b",", f.read())

    def test_a_photo_without_a_place_stops(self):
        # 829 a photo that can't be placed would leave a hole nobody sees
        lone = {"ZILINA_0-0.tif": b"photo"}
        odd = {"Zilina.tif": b"photo", "Zilina.tfw": world(0, 0)}
        for name, members in (("no world file", lone), ("odd name", odd), ("nothing", {})):
            with self.subTest(name), self.assertRaises(SystemExit):
                self.listing(members)


class Blocks(Zips):
    def test_a_blocks_name_is_its_south_west_corner(self):
        # 829 kilometres west and south of the origin of S-JTSK, both negative in Slovakia
        self.assertEqual(sk.block_box(BLOCK), (-460_000, -1_180_000, -440_000, -1_160_000))
        self.assertEqual(sk.block_of((-460_000, -1_180_000)), BLOCK)
        self.assertEqual(sk.block_of((-442_500, -1_162_000)), BLOCK)
        self.assertNotEqual(sk.block_of((-440_000, -1_162_000)), BLOCK)
        self.assertNotEqual(sk.block_of((-442_500, -1_160_000)), BLOCK)

    def test_a_wrong_block_name_stops(self):
        # 829 a name of another source or a cut name is refused
        for name in ("SWISSIMAGE_20cm_E2600_N1200.tif", "SK_ORTHO_20cm_W460.tif", BLOCK + ".part"):
            with self.subTest(name), self.assertRaises(SystemExit):
                sk.block_box(name)

    def test_every_block_is_listed_once(self):
        # 829 two archives meet inside one block, which is still built once
        west = sheet("A_0-0", -442_500, -1_160_000)
        east = {**sheet("B_0-0", -445_000, -1_160_000), **sheet("B_0-9", -445_000, -1_178_000)}
        far = sheet("C_0-0", -300_000, -1_160_000)
        got = sk.block_files(self.listing(west, {**east, **far}))
        self.assertEqual(got, [("SK_ORTHO_20cm_W300_S1180.tif", ""), (BLOCK, "")])

    def test_the_settings_name_the_archives_and_their_folder(self):
        # 829 the archives are a setting, so a newer cycle is swapped in without code
        conf = sk.settings()
        self.assertEqual(len(conf["zips"]), 6)
        self.assertTrue(all(u.startswith("https://") and u.endswith(".zip") for u in conf["zips"]))
        self.assertEqual(sk.folder(), ("Ortofotomozaika 2020-2022 20 cm",))


class Cycles(Zips):
    def test_each_cycle_names_its_blocks_apart(self):
        # 830 three cycles share Slovakia's cells, so only the prefix tells whose ZIPs a block needs
        cell = (-460_000, -1_180_000)
        names = {k: sk.block_of(cell, p) for k, p in sk.CYCLES.items()}
        self.assertEqual(len(set(names.values())), 3)
        for source, name in names.items():
            self.assertEqual(sk.source_of(name), source)
            self.assertEqual(sk.block_box(name), (-460_000, -1_180_000, -440_000, -1_160_000))
        self.assertEqual(names["ofmozaika_sk_2023_drive"], "SK_ORTHO2023_15cm_W460_S1180.tif")

    def test_a_prefix_of_no_cycle_stops(self):
        # 830 a block of a cycle nobody set up would be built from the wrong ZIPs
        for name in ("SK_ORTHO2021_20cm_W460_S1180.tif", "SK_ORTHO_W460_S1180.tif"):
            with self.subTest(name), self.assertRaises(SystemExit):
                sk.source_of(name)

    def test_a_cycles_blocks_carry_its_prefix(self):
        # 830 the listing of the newest cycle names its blocks with the newest prefix
        listing = self.listing(sheet("A_0-0", -442_500, -1_160_000))
        got = sk.block_files(listing, source="ofmozaika_sk_2023_drive")
        self.assertEqual(got, [("SK_ORTHO2023_15cm_W460_S1180.tif", "")])

    def test_every_cycle_has_its_own_folder_and_archives(self):
        # 830 a shared folder would count one cycle's blocks as another's and skip them
        folders, archives = set(), set()
        for source in sk.CYCLES:
            conf = sk.settings(source=source)
            self.assertEqual(conf["drive"][0], "Slovakia")
            folders.add(sk.folder(source))
            self.assertTrue(conf["zips"] and all(u.startswith("https://") for u in conf["zips"]))
            archives.update(conf["zips"])
        self.assertEqual(len(folders), 3)
        self.assertEqual(len(archives), 6 + 6 + 3)
        newest = sk.settings(source="ofmozaika_sk_2023_drive")["zips"]
        self.assertTrue(all("3_cyklus_2023-2025" in u for u in newest))

    def test_a_block_is_built_from_its_own_cycles_archives(self):
        # 830 a 2023 block given no listing reads the 2023 ZIPs from the settings
        asked, listing = [], self.listing(sheet("A_0-0", -442_500, -1_160_000))

        def sheets(urls=None, remote=None, source=sk.SOURCE):
            asked.append(source)
            return listing

        real, sk.sheets = sk.sheets, sheets
        self.addCleanup(setattr, sk, "sheets", real)
        name = "SK_ORTHO2023_15cm_W460_S1180.tif"
        self.assertEqual(sk.build_block(name, self.work, Net()), os.path.join(self.work, name))
        self.assertEqual(asked, ["ofmozaika_sk_2023_drive"])


class Build(Zips):
    def test_a_block_takes_its_own_sheets_and_a_later_archive_lies_on_top(self):
        # 829 gdalbuildvrt paints in the list's order; the work files go
        both = sheet("A_0-0", -442_500, -1_160_000, b"old")
        newer = sheet("A_0-0", -442_500, -1_160_000, b"new")
        listing = self.listing({**both, **sheet("C_0-0", -300_000, -1_160_000)}, newer)
        net, seen = Net(), []

        def run(cmd):
            if cmd[0] == "gdalbuildvrt":
                with open(cmd[cmd.index("-input_file_list") + 1], encoding="utf-8") as f:
                    for path in f.read().split():
                        self.assertTrue(os.path.isfile(path[:-3] + "tfw"))
                        with open(path, "rb") as photo:
                            seen.append(photo.read())
            return Net.run(net, cmd)

        net.run = run
        dest = sk.build_block(BLOCK, self.work, net, listing)
        self.assertEqual(seen, [b"oldA_0-0", b"newA_0-0"])
        self.assertEqual([c[0] for c in net.cmds], ["gdalbuildvrt", "gdal_translate"])
        self.assertIn("EPSG:5514", net.cmds[0])
        self.assertEqual(dest, os.path.join(self.work, BLOCK))
        self.assertEqual(os.listdir(self.work), [BLOCK])

    def test_a_block_with_no_sheet_stops(self):
        # 829 an empty block would go to Drive as a photo of nothing
        with self.assertRaises(SystemExit):
            sk.build_block(BLOCK, self.work, Net(), self.listing(sheet("C_0-0", -300_000, -1_160_000)))

    def test_a_sheet_that_comes_broken_is_asked_again_and_then_stops(self):
        # 829 the ZIP's checksum tells a damaged photo, which gdal might draw half grey
        archives, found = self.listing(sheet("A_0-0", -442_500, -1_160_000))
        good, tries = archives[0].extract_span, []

        def flaky(broken):
            def extract(entries, on_file):
                tries.append(1)
                if len(tries) <= broken:
                    return on_file(entries[0], io.BytesIO(b"damaged"))
                return good(entries, on_file)

            return extract

        archives[0].extract_span = flaky(1)
        with redirect_stdout(io.StringIO()):
            path = sk.unpack(archives[0], found[0], self.work)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"photoA_0-0")
        self.assertEqual(len(tries), 2)
        tries.clear()
        archives[0].extract_span = flaky(sk.TRIES)
        with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            sk.unpack(archives[0], found[0], self.work)
        self.assertEqual(len(tries), sk.TRIES)

    @needs("PIL")
    @needs_cmd("gdalbuildvrt", "gdal_translate", "gdalinfo")
    def test_a_real_block_is_placed_and_masked(self):
        # 829 gdal reads the world files, sets S-JTSK and masks the gap between two sheets
        from PIL import Image

        def photo(colour):
            buf = io.BytesIO()
            Image.new("RGB", (50, 40), colour).save(buf, "TIFF")
            return buf.getvalue()

        members = {
            "A_0-0.tif": photo((200, 0, 0)),
            "A_0-0.tfw": world(-442_500, -1_160_000, 50),
            "A_2-0.tif": photo((0, 0, 200)),
            "A_2-0.tfw": world(-447_500, -1_160_000, 50),
        }
        dest = sk.build_block(BLOCK, self.work, raw, self.listing(members))
        done = subprocess.run(["gdalinfo", "-json", dest], capture_output=True, text=True, check=True)
        info = json.loads(done.stdout)
        self.assertEqual(info["size"], [150, 40])
        self.assertEqual(info["cornerCoordinates"]["upperLeft"], [-447_500, -1_160_000])
        self.assertIn('ID["EPSG",5514]', info["coordinateSystem"]["wkt"])
        self.assertEqual(info["bands"][0]["mask"]["flags"], ["PER_DATASET"])


if __name__ == "__main__":
    unittest.main()
