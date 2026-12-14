import io
import unittest
from unittest import mock

from load import worker

czech = worker("drive/czech.py", name="drive_czech")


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
            czech.sheet_url("DMR5G", "302_5550"), "https://openzu.cuzk.gov.cz/opendata/DMR5G/epsg-3045/302_5550.zip"
        )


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

        with mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(czech.read_feed("DMR5G", opener, sleep=lambda s: None), "<feed/>")

    def test_read_feed_gives_up(self):
        # 686 a feed that never comes stops the run
        def opener(req, timeout=None):
            raise OSError("reset")

        with mock.patch("sys.stdout", io.StringIO()), self.assertRaises(SystemExit):
            czech.read_feed("DMR5G", opener, sleep=lambda s: None)

    def test_files(self):
        # 687 the adapter hands the engine each sheet's zip name and address
        files = czech.files("DMR5G", feed("DMR5G", SHEETS))
        self.assertEqual(len(files), len(SHEETS))
        first = sorted(SHEETS)[0]
        self.assertEqual(files[0], (f"{first}.zip", czech.sheet_url("DMR5G", first)))


if __name__ == "__main__":
    unittest.main()
