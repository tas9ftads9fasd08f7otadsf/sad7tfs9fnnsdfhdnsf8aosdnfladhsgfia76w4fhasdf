"""790 raw.py's countries live in sources.py; raw.py still names them as before."""

import sys
import unittest

from load import worker

raw = worker("drive/raw.py", name="drive_raw")
sources = worker("drive/sources.py", name="drive_sources")


class Sources(unittest.TestCase):
    def test_raw_names_the_same_table(self):
        # 790 callers keep `raw.Source` and `raw.SOURCES`, one table, not a copy
        self.assertIs(raw.SOURCES, sources.SOURCES)
        self.assertIs(raw.Source, sources.Source)

    def test_every_country_once(self):
        # 790 a key picks one source by `--source`, so no two may share it
        keys = [s.key for s in raw.SOURCES]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertIn("canada-grid", keys)
        self.assertEqual(raw.source_or_die("austria").country, "Austria")


if __name__ == "__main__":
    sys.exit(unittest.main())
