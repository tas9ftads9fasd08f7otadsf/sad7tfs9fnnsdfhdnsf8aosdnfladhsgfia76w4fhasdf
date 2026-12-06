"""647 AEMET's free-text bulletin for the Navarrese and Aragonese Pyrenees, mapped to CAAML."""

import os
import unittest

from load import FIXTURES, worker

caaml = worker("avalanche/caaml.py", "caaml")
outline = worker("avalanche/outline.py", "outline")

HERE = os.path.join(FIXTURES, "avalanche", "mapped")


def raw(name):
    with open(os.path.join(HERE, name), "rb") as f:
        return f.read()


def made_up(old, new):
    return raw("aemet-made-up.xml").replace(old.encode("iso-8859-1"), new.encode("iso-8859-1"))


class Aemet(unittest.TestCase):
    def test_season_over_gives_nothing(self):
        # 647 AEMET's real end-of-season notice is no bulletin and no error
        self.assertEqual(caaml.parse(raw("aemet-season-over.xml"), "aemet-xml", "es"), [])

    def test_highest_level_said_and_zones(self):
        # 647 limitado (2) below, notable (3) above: the highest, for the five zones
        (b,) = caaml.parse(raw("aemet-made-up.xml"), "aemet-xml", "es")
        self.assertEqual(b["dangerRatings"], [{"mainValue": "considerable"}])
        self.assertEqual([r["regionID"] for r in b["regions"]], ["ES-NA", "ES-JA", "ES-GA", "ES-SO", "ES-RI"])
        self.assertEqual(b["bulletinID"], "aemet-arn1-2027-01-14")

    def test_weak_layer_and_strong_wind_are_no_level(self):
        # 647 "capa débil" and "rachas fuertes" tell no danger level
        (b,) = caaml.parse(made_up("notable (3)", "más alto"), "aemet-xml", "es")
        self.assertEqual(b["dangerRatings"], [{"mainValue": "moderate"}])

    def test_number_dash_word(self):
        # 647 the scale's "4 - fuerte" form
        (b,) = caaml.parse(made_up("limitado (2)", "4 - fuerte"), "aemet-xml", "es")
        self.assertEqual(b["dangerRatings"], [{"mainValue": "high"}])

    def test_peligro_then_word(self):
        # 647 "peligro muy fuerte" without a number
        (b,) = caaml.parse(made_up("nivel de peligro: limitado (2)", "peligro muy fuerte"), "aemet-xml", "es")
        self.assertEqual(b["dangerRatings"], [{"mainValue": "very_high"}])

    def test_madrid_day_held_two_days(self):
        # 647 made on the 14th for the 15th: from the 14th's Madrid midnight, two days
        (b,) = caaml.parse(raw("aemet-made-up.xml"), "aemet-xml", "es")
        self.assertEqual(b["validTime"], {"startTime": "2027-01-13T23:00:00Z", "endTime": "2027-01-15T23:00:00Z"})

    def test_text_without_heading(self):
        # 647 the comment starts after the date line, accents read as ISO-8859-1
        (b,) = caaml.parse(raw("aemet-made-up.xml"), "aemet-xml", "es")
        self.assertTrue(b["avalancheActivity"]["comment"].startswith("Estimación del nivel"))

    def test_navarre_alone(self):
        # 647 a Navarrese bulletin names only ES-NA
        page = made_up("Pirineo navarro y aragonés", "Pirineo navarro").replace(b"Pirineo Aragon", b"Pirineo Navarr")
        (b,) = caaml.parse(page, "aemet-xml", "es")
        self.assertEqual([r["regionID"] for r in b["regions"]], ["ES-NA"])

    def test_unread_level_raises(self):
        # 647 wording this mapping does not know is reported, never guessed
        with self.assertRaises(caaml.CaamlError):
            caaml.parse(made_up("limitado (2)", "bajo").replace(b"notable (3)", b"alto"), "aemet-xml", "es")

    def test_no_date_or_zone_raises(self):
        # 647 without the day made or a known zone there is no bulletin to place
        with self.assertRaises(caaml.CaamlError):
            caaml.parse(made_up("Elaborado el día", "Hecho"), "aemet-xml", "es")
        page = made_up("Pirineo navarro y aragonés", "Sierra Nevada").replace(b"Pirineo Aragon", b"Sierra")
        with self.assertRaises(caaml.CaamlError):
            caaml.parse(page, "aemet-xml", "es")

    def test_other_xml_raises(self):
        # 647 another service's XML is not read as AEMET's
        with self.assertRaises(caaml.CaamlError):
            caaml.parse(b"<avalanche/>", "aemet-xml", "es")


class Outline(unittest.TestCase):
    def test_name_matches_a_region_inside(self):
        # 647 the outline's AEMET for all of ES is read by a source of five of its zones
        own = {"name": "AEMET", "regions": ["ES-NA", "ES-JA"], "bulletins": [{"format": "aemet-xml"}]}
        service = {"name": "AEMET", "regions": ["ES"]}
        self.assertTrue(outline.replaced(service, [own]))
        self.assertEqual(outline.owners(service, [own]), [own])

    def test_name_alone_is_not_enough(self):
        # 647 the same name elsewhere replaces nothing
        own = {"name": "AEMET", "regions": ["ES-NA"], "bulletins": [{"format": "topr-html"}]}
        self.assertFalse(outline.replaced({"name": "AEMET", "regions": ["FR"]}, [own]))


if __name__ == "__main__":
    unittest.main()
