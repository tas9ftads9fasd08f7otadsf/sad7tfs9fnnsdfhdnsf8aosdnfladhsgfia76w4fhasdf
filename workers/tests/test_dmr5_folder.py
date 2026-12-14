import io
import os
import unittest
from unittest import mock

from load import worker

dmr5 = worker("drive/dmr5.py")

SK = "1SlovakiaFolderIdXXXXXXXXXXXXXX"


class PickCountry(unittest.TestCase):
    def test_named_slovakia(self):
        # 689 DMR 5.0 moved into the Slovakia folder under the LiDAR root
        self.assertEqual(dmr5.pick_country([("a", "Austria"), (SK, "Slovakia")]), SK)

    def test_case_and_spaces(self):
        # 689 a folder typed in another case or with a trailing space is still found
        self.assertEqual(dmr5.pick_country([(SK, " slovakia ")]), SK)

    def test_other_names(self):
        # 689 the Slovak and short names count too
        for name in ("Slovensko", "SK"):
            self.assertEqual(dmr5.pick_country([(SK, name)]), SK)

    def test_none(self):
        # 689 a root without Slovakia gives none, not another country
        self.assertIsNone(dmr5.pick_country([("a", "Austria"), ("c", "Czech")]))
        self.assertIsNone(dmr5.pick_country([]))


class ModelFolder(unittest.TestCase):
    def test_root_lookup(self):
        # 689 builds find DMR 5.0 in the root's Slovakia folder
        with (
            mock.patch.dict(os.environ, {"DMR5_FOLDER": ""}),
            mock.patch.object(dmr5, "subfolders", return_value=[(SK, "Slovakia")]) as sub,
        ):
            self.assertEqual(dmr5.model_folder(object()), SK)
        self.assertEqual(sub.call_args.args[1], dmr5.ROOT_ID)

    def test_override(self):
        # 689 DMR5_FOLDER, an id or a link, wins without listing the root
        link = f"https://drive.google.com/drive/folders/{SK}"
        for value in (SK, link):
            with (
                mock.patch.dict(os.environ, {"DMR5_FOLDER": value}),
                mock.patch.object(dmr5, "subfolders") as sub,
            ):
                self.assertEqual(dmr5.model_folder(object()), SK)
            sub.assert_not_called()

    def test_missing(self):
        # 689 a root without Slovakia stops the run naming what it holds
        with (
            mock.patch.dict(os.environ, {"DMR5_FOLDER": ""}),
            mock.patch.object(dmr5, "subfolders", return_value=[("a", "Austria")]),
            self.assertRaises(SystemExit) as caught,
        ):
            dmr5.model_folder(object())
        self.assertIn("Austria", str(caught.exception))
        self.assertIn("DMR5_FOLDER", str(caught.exception))


class ResolveIds(unittest.TestCase):
    def setUp(self):
        dmr5._IDS = None
        self.addCleanup(setattr, dmr5, "_IDS", None)

    @staticmethod
    def f(name, size):
        return {"id": name + "-id", "name": name, "size": size, "owned": True}

    def test_reads_the_found_folder(self):
        # 689 the model is listed in the folder found, not a fixed old id
        listed = [self.f("dmr5_etrs89.tif", 9), self.f("dmr5_etrs89.tif.ovr", 3)]
        with (
            mock.patch.object(dmr5, "model_folder", return_value=SK),
            mock.patch.object(dmr5.folder, "listing", return_value=(listed, [])) as listing,
            mock.patch("sys.stdout", io.StringIO()),
        ):
            self.assertEqual(dmr5.resolve_ids(object()), ("dmr5_etrs89.tif-id", "dmr5_etrs89.tif.ovr-id"))
        self.assertEqual(listing.call_args.args[1], SK)

    def test_empty_folder(self):
        # 689 a Slovakia folder without the model stops the run
        with (
            mock.patch.object(dmr5, "model_folder", return_value=SK),
            mock.patch.object(dmr5.folder, "listing", return_value=([], [])),
            self.assertRaises(SystemExit) as caught,
        ):
            dmr5.resolve_ids(object())
        self.assertIn(SK, str(caught.exception))


if __name__ == "__main__":
    unittest.main()
