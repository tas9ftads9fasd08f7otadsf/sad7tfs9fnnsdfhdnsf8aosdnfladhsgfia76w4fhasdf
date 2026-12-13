import io
import os
import unittest
from contextlib import chdir, redirect_stdout

from load import WORKERS

LINT = os.path.join(WORKERS, "lint", "catalog.py")


def lint_globals():
    """the lint's globals, from its source up to the report that exits."""
    with open(LINT) as f:
        source = f.read().split("\nfor b in bad:")[0]
    namespace = {"__file__": LINT, "__name__": "lint_catalog"}
    with chdir(os.path.dirname(WORKERS)), redirect_stdout(io.StringIO()):
        exec(compile(source, LINT, "exec"), namespace)
    return namespace


class WriteCatalogSignatureTests(unittest.TestCase):
    """580 the catalog lint finds `write_catalog`'s `only` mode however the signature wraps."""

    @classmethod
    def setUpClass(cls):
        cls.lint = lint_globals()

    # 580 ruff format put one parameter a line and the lint no longer found the signature
    def test_a_wrapped_signature_is_found(self):
        wrapped = 'def write_catalog(\n    path,\n    parts,\n    regions,\n    uploaded,\n    man,\n    only="",\n'
        self.assertTrue(self.lint["WRITE_CATALOG"].search(wrapped))

    # 580
    def test_a_one_line_signature_is_found(self):
        self.assertTrue(
            self.lint["WRITE_CATALOG"].search('def write_catalog(path, parts, regions, uploaded, man, only=""):')
        )

    # 580
    def test_a_signature_without_only_is_not(self):
        self.assertFalse(self.lint["WRITE_CATALOG"].search("def write_catalog(path, parts, regions, uploaded, man):"))

    # 580 the repo's own catalog code passes, formatted
    def test_the_formatted_catalog_passes(self):
        self.assertEqual([b for b in self.lint["bad"] if "write_catalog" in b], [])


class RangeKeyTests(unittest.TestCase):
    """679 a range's key is dashed and shared with no region, subregion or range."""

    @classmethod
    def setUpClass(cls):
        cls.lint = lint_globals()

    def settings(self, ranges, regions=None):
        return {"maps": {"mountains": {"ranges": ranges}}, "regions": regions or {}}

    def test_the_repo_passes(self):
        self.assertEqual([b for b in self.lint["bad"] if "range" in b or "key `" in b], [])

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
            ("lower case", "sk-01", 1),
            ("no number", "SK", 1),
            ("three digits", "SK-001", 1),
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
