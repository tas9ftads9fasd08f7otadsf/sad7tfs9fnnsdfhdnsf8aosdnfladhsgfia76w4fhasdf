import io
import os
import unittest
from contextlib import chdir, redirect_stdout

from load import WORKERS, worker

ranges = worker("lint/ranges.py")


class RangeKeyTests(unittest.TestCase):
    """679 a range's key is dashed and shared with no region, subregion or range."""

    @classmethod
    def setUpClass(cls):
        cls.lint = {k: getattr(ranges, k) for k in ("range_problems", "key_clashes")}

    def settings(self, ranges, regions=None):
        return {"maps": {"mountains": {"ranges": ranges}}, "regions": regions or {}}

    def test_the_repo_passes(self):
        with chdir(os.path.dirname(WORKERS)), redirect_stdout(io.StringIO()):
            self.assertEqual(ranges.main(), 0)

    def test_range_keys_table(self):
        cases = [
            ("dashed", {"vysoke-tatry-zapad": {"eaws": "SK-02"}}, 0),
            ("one word", {"pieniny": {}}, 0),
            ("underscored", {"vysoke_tatry": {}}, 1),
            ("capital", {"Pieniny": {}}, 1),
            ("trailing dash", {"pieniny-": {}}, 1),
            ("double dash", {"a--b": {}}, 1),
            ("empty", {"": {}}, 1),
            ("a comment", {"_comment": ["x"]}, 0),
            ("none at all", {}, 0),
        ]
        for name, ranges, want in cases:
            with self.subTest(name):
                self.assertEqual(len(self.lint["range_problems"](self.settings(ranges))), want)

    def test_a_range_key_a_region_has_is_refused(self):
        found = self.lint["range_problems"](self.settings({"velka": {}}, {"velka": {}}))
        self.assertEqual(len(found), 1)
        self.assertIn("also a region key", found[0])

    def test_eaws_ids_table(self):
        cases = [
            ("a micro-region", "SK-01", 0),
            ("a sub-region", "AT-07-12", 0),
            # 734 karwendel west is a micro-region's half
            ("a sub-region's half", "AT-07-04-01", 0),
            # 755 every shape on the EAWS list
            ("four levels", "AT-02-01-02-01", 0),
            ("one digit", "RO-1", 0),
            ("three digits", "UA-001", 0),
            ("four digits", "CH-1111", 0),
            ("letters", "ES-CT-L-04", 0),
            ("letters between numbers", "IT-32-BZ-01-01", 0),
            ("mixed case", "IT-MeteoMont-01-1", 0),
            ("a digit on the country", "SI2", 0),
            ("a whole country", "LI", 0),
            ("lower case", "sk-01", 1),
            ("a lower case group", "AT-ty", 1),
            ("an empty group", "AT--07", 1),
            ("a dash at the end", "AT-07-", 1),
            ("an underscore", "AT_07", 1),
            ("a three-letter country", "AUT-07", 1),
            ("none", None, 0),
        ]
        for name, eaws, want in cases:
            with self.subTest(name):
                entry = {} if eaws is None else {"eaws": eaws}
                self.assertEqual(len(self.lint["range_problems"](self.settings({"a-b": entry}))), want)

    def test_two_ranges_with_one_eaws_id_are_refused(self):
        found = self.lint["range_problems"](self.settings({"a": {"eaws": "SK-01"}, "b": {"eaws": "SK-01"}}))
        self.assertEqual(len(found), 1)
        self.assertIn("SK-01", found[0])

    def test_a_key_used_twice_in_a_catalog_is_refused(self):
        # 679 vysoke_tatry named a range and a subregion, which shared one record in the app
        node = {"maps": {}}
        cases = [
            ("range and subregion", {"sk": {"subregions": {"vt": node}}, "mountains": {"ranges": {"vt": node}}}, 1),
            ("region and range", {"sk": {"regions": {"vt": node}}, "mountains": {"ranges": {"vt": node}}}, 1),
            ("two ranges", {"mountains": {"ranges": {"a": node, "b": node}}}, 0),
            ("a range named as a country", {"vt": {}, "mountains": {"ranges": {"vt": node}}}, 1),
            ("nothing", {}, 0),
            ("metadata", {"_updated_ts": 1}, 0),
        ]
        for name, data, want in cases:
            with self.subTest(name):
                self.assertEqual(len(self.lint["key_clashes"]("maps.json", data)), want)


if __name__ == "__main__":
    unittest.main()
