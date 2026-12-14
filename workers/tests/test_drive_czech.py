import io
import os
import tempfile
import unittest
from unittest import mock

from load import worker

czech = worker("drive/czech.py", name="drive_czech")

ROOT = "1ijMMNA52eyZlNzbYgDyntKF3f2ReQama"


def feed(product, sheets):
    return "".join(
        f"<id>https://atom.cuzk.gov.cz/{product}-ETRS89/datasetFeeds/CZ-00025712-CUZK_{product}-ETRS89_{s}.xml</id>"
        for s in sheets
    )


SHEETS = [f"{300 + i // 1000}_{5000 + i % 1000}" for i in range(czech.MIN_SHEETS)]


class Names(unittest.TestCase):
    def test_urls(self):
        # 686 the feed and a sheet's zip as ČÚZK serves them
        self.assertEqual(czech.feed_url("DMR5G"), "https://atom.cuzk.gov.cz/DMR5G-ETRS89/DMR5G-ETRS89.xml")
        self.assertEqual(
            czech.sheet_url("DMR4G", "302_5550"), "https://openzu.cuzk.gov.cz/opendata/DMR4G/epsg-3045/302_5550.zip"
        )

    def test_unknown_product(self):
        # 686 a typo is an error, not an empty product
        with self.assertRaises(SystemExit):
            czech.product_or_die("DMR6G")

    def test_dmr4g_not_copied(self):
        # 686 DMR 4G is a 5 m grid made from DMR 5G's points, so only DMR 5G is offered
        self.assertEqual(czech.PRODUCTS, ("DMR5G",))
        with self.assertRaises(SystemExit):
            czech.product_or_die("DMR4G")


class Feed(unittest.TestCase):
    def test_sheets_sorted_and_once(self):
        # 686 a sheet listed twice is copied once, in a stable order
        got = czech.sheets_in(feed("DMR5G", list(reversed(SHEETS)) + SHEETS[:3]), "DMR5G")
        self.assertEqual(got, sorted(SHEETS))

    def test_other_product_ignored(self):
        # 686 ids of another product don't count as this one's sheets
        with self.assertRaises(SystemExit):
            czech.sheets_in(feed("DMR4G", SHEETS), "DMR5G")

    def test_short_feed(self):
        # 686 a truncated feed must not read as a smaller country
        with self.assertRaises(SystemExit):
            czech.sheets_in(feed("DMR5G", SHEETS[:-1]), "DMR5G")

    def test_empty_feed(self):
        # 686 an empty answer stops the run
        with self.assertRaises(SystemExit):
            czech.sheets_in("", "DMR5G")

    def test_read_feed_retries(self):
        # 686 ČÚZK dropping the 30 MB feed is retried
        answers = [OSError("reset"), io.BytesIO(b"<feed/>")]

        def opener(req, timeout=None):
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        self.assertEqual(czech.read_feed("DMR5G", opener, sleep=lambda s: None), "<feed/>")

    def test_read_feed_gives_up(self):
        # 686 a feed that never comes stops the run
        def opener(req, timeout=None):
            raise OSError("reset")

        with mock.patch("sys.stdout", io.StringIO()), self.assertRaises(SystemExit):
            czech.read_feed("DMR5G", opener, sleep=lambda s: None)


class Batch(unittest.TestCase):
    SHEETS = ["1_1", "1_2", "1_3", "1_4", "1_5"]

    def test_nothing_on_drive(self):
        # 686 an empty folder starts at the first sheet
        self.assertEqual(czech.pick_batch(self.SHEETS, set(), 2), (["1_1", "1_2"], 5))

    def test_copied_sheets_skipped(self):
        # 686 a sheet on Drive is not copied again
        self.assertEqual(czech.pick_batch(self.SHEETS, {"1_1.zip", "1_3.zip"}, 2), (["1_2", "1_4"], 3))

    def test_batch_larger_than_left(self):
        # 686 the last batch holds what is left
        self.assertEqual(czech.pick_batch(self.SHEETS, {"1_1.zip", "1_2.zip"}, 500), (["1_3", "1_4", "1_5"], 3))

    def test_all_on_drive(self):
        # 686 nothing left gives an empty batch
        done = {s + ".zip" for s in self.SHEETS}
        self.assertEqual(czech.pick_batch(self.SHEETS, done, 2), ([], 0))

    def test_then_after(self):
        # 686 the chain stays on the chosen product while sheets remain, then ends without starting another
        self.assertEqual(czech.then_after("DMR5G", 500, 501), "DMR5G")
        self.assertEqual(czech.then_after("DMR5G", 500, 500), "")
        self.assertEqual(czech.then_after("DMR5G", 0, 0), "")
        self.assertEqual(czech.then_after("DMR4G", 3, 3), "")
        self.assertEqual(czech.then_after("DMR4G", 0, 0), "")

    def test_outputs_are_key_value(self):
        # 686 every line GitHub reads is one key=value
        for line in czech.batch_outputs("DMR5G", 500, 9000, "DMR5G"):
            self.assertRegex(line, r"^[a-z_]+=[^\n]*$")

    def test_batch_below_one(self):
        # 686 a batch of 0 would chain forever without copying
        with self.assertRaises(SystemExit):
            czech.main(["--next", f"--root={ROOT}", "--batch=0"])


class Verify(unittest.TestCase):
    @staticmethod
    def f(name, size, md5, path=None):
        return {"name": name, "path": path or name, "size": size, "raw": {"md5Checksum": md5}}

    def test_drive_copies(self):
        # 686 files directly in the folder with their md5; subfolders don't count
        got = czech.drive_copies([self.f("a.zip", 3, "x"), self.f("a.zip", 3, "x"), self.f("b.zip", 1, "y", "o/b.zip")])
        self.assertEqual(got, {"a.zip": [{"size": 3, "md5": "x"}] * 2})

    def test_failures(self):
        # 686 each sent sheet must be on Drive once, with its size and md5
        copies = {"ok.zip": [{"size": 3, "md5": "x"}], "short.zip": [{"size": 2, "md5": "x"}]}
        sent = [("ok.zip", 3, "x"), ("short.zip", 3, "x"), ("gone.zip", 3, "x")]
        bad = czech.failures(sent, copies)
        self.assertEqual(len(bad), 2)
        self.assertTrue(bad[0].startswith("short.zip: "))
        self.assertTrue(bad[1].startswith("gone.zip: "))

    def test_no_failures(self):
        # 686 a clean batch has nothing to report
        self.assertEqual(czech.failures([("a.zip", 3, "x")], {"a.zip": [{"size": 3, "md5": "x"}]}), [])


class Runs(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.batch = os.path.join(self.dir.name, "batch.txt")
        self.output = os.path.join(self.dir.name, "out.txt")

    def patches(self, listing):
        def ensure_path(creds, root, parts):
            print(f'    folder "{parts[-1]}" made')
            return "P1"

        return [
            mock.patch.object(czech.austria.auth, "from_env", return_value=object()),
            mock.patch.object(czech.folder, "ensure_path", ensure_path),
            mock.patch.object(czech.folder, "listing", return_value=(listing, [])),
            mock.patch("sys.stdout", io.StringIO()),
        ]

    def test_next(self):
        # 686 a folder message stays out of the outputs and the batch file holds the sheets
        on_drive = [{"name": SHEETS[0] + ".zip", "path": SHEETS[0] + ".zip", "size": 9}]
        ps = self.patches(on_drive) + [mock.patch.object(czech, "read_feed", return_value=feed("DMR5G", SHEETS))]
        for p in ps:
            p.start()
        try:
            code = czech.main(
                ["--next", f"--root={ROOT}", "--batch=2", f"--batch-file={self.batch}", f"--output={self.output}"]
            )
        finally:
            for p in ps:
                p.stop()
        self.assertEqual(code, 0)
        with open(self.output) as f:
            left = len(SHEETS) - 1
            self.assertEqual(f.read().splitlines(), ["product=DMR5G", "count=2", f"left={left}", "then=DMR5G"])
        with open(self.batch) as f:
            self.assertEqual(f.read().split(), sorted(SHEETS)[1:3])

    def run_copy(self, drive_md5):
        with open(self.batch, "w") as f:
            f.write("1_1\n1_2\n")
        uploads = []

        def download(product, sheet, out):
            os.makedirs(out, exist_ok=True)
            path = os.path.join(out, sheet + ".zip")
            with open(path, "wb") as f:
                f.write(b"abc")
            return path

        def upload(creds, path, name, parent, description=""):
            uploads.append((name, parent))

        listing = [{"name": n, "path": n, "size": 3, "raw": {"md5Checksum": drive_md5}} for n in ("1_1.zip", "1_2.zip")]
        ps = self.patches(listing) + [
            mock.patch.object(czech, "download", download),
            mock.patch.object(czech.folder, "upload", upload),
        ]
        for p in ps:
            p.start()
        try:
            code = czech.main(
                [
                    "--copy",
                    f"--root={ROOT}",
                    "--product=DMR5G",
                    f"--batch-file={self.batch}",
                    f"--out={self.dir.name}/dl",
                ]
            )
        finally:
            for p in ps:
                p.stop()
        return code, uploads

    def test_copy(self):
        # 686 each sheet is uploaded to the product folder, its local copy removed, then checked
        code, uploads = self.run_copy("900150983cd24fb0d6963f7d28e17f72")
        self.assertEqual(code, 0)
        self.assertEqual(uploads, [("1_1.zip", "P1"), ("1_2.zip", "P1")])
        self.assertEqual(os.listdir(f"{self.dir.name}/dl"), [])

    def test_copy_with_other_bytes_on_drive(self):
        # 686 a copy whose md5 differs fails the run, which stops the chain
        code, _ = self.run_copy("ffff")
        self.assertEqual(code, 1)


class Space(unittest.TestCase):
    def test_czech_sizes(self):
        # 686 the space check takes Czechia's sizes instead of Austria's
        space = czech.austria.space_problem
        self.assertEqual(space(czech.ALL_SHEETS, czech.LARGEST_SHEET, czech.ALL_SHEETS), ("", ""))
        self.assertEqual(space(czech.LARGEST_SHEET, czech.LARGEST_SHEET, czech.ALL_SHEETS)[0], "warning")
        self.assertEqual(space(czech.LARGEST_SHEET - 1, czech.LARGEST_SHEET, czech.ALL_SHEETS)[0], "error")


if __name__ == "__main__":
    unittest.main()
