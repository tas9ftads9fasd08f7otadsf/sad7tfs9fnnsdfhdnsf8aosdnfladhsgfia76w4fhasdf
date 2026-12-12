"""Smoothing along a contour's length in `smooth-shapes.py`."""

import math
import random
import unittest

from load import worker

smooth = worker("contours-rocks/smooth-shapes.py")

CELL = 5.0


def wavy(length, wave, amplitude, jitter=0.0, seed=7):
    """A line along x with a sine of `wave` metres and random jitter at the cell's scale."""
    rnd = random.Random(seed)
    pts = []
    for i in range(int(length / 1.0) + 1):
        x = float(i)
        y = amplitude * math.sin(2 * math.pi * x / wave) + rnd.uniform(-jitter, jitter)
        pts.append((x, y))
    return pts


def residual(pts, reference):
    """Root mean square of how far each point lies from `reference(x)`."""
    return math.sqrt(sum((y - reference(x)) ** 2 for x, y in pts) / len(pts))


def area(ring):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:]))) / 2


class SmoothAlongTests(unittest.TestCase):
    # 677 jitter under the model's cell is what makes a contour look shaky; one cell halves it
    def test_one_cell_takes_off_the_jitter_and_keeps_the_terrain(self):
        line = wavy(1000, 200, 20, jitter=1.0)
        terrain = lambda x: 20 * math.sin(2 * math.pi * x / 200)  # noqa: E731
        out = smooth.smooth_along(line, CELL, False)
        self.assertLess(residual(out, terrain), residual(line, terrain) / 2)
        peak = max(abs(y) for x, y in out if 100 < x < 900)
        self.assertGreater(peak, 20 * 0.97, "a 200 m wave lost more than 3 % to one cell")

    # 677 more σ takes more of the shape: two cells must not keep more than one does
    def test_a_wider_sigma_takes_more_of_a_short_wave(self):
        line = wavy(600, 30, 5)
        one = max(abs(y) for x, y in smooth.smooth_along(line, CELL, False) if 100 < x < 500)
        two = max(abs(y) for x, y in smooth.smooth_along(line, 2 * CELL, False) if 100 < x < 500)
        self.assertLess(two, one)

    # 677 the ends stay, so two pieces of one contour still meet at a tile border
    def test_an_open_line_keeps_its_ends(self):
        line = wavy(300, 50, 4, jitter=1.0)
        out = smooth.smooth_along(line, CELL, False)
        self.assertEqual(out[0], line[0])
        self.assertEqual(out[-1], line[-1])

    # 677 a ring stays closed and keeps its area, so a rock stays a valid polygon
    def test_a_ring_stays_closed_and_keeps_its_area(self):
        ring = [(100 * math.cos(t / 50 * 2 * math.pi), 100 * math.sin(t / 50 * 2 * math.pi)) for t in range(50)]
        ring.append(ring[0])
        out = smooth.smooth_along(ring, CELL, True)
        self.assertEqual(out[0], out[-1])
        self.assertAlmostEqual(area(out) / area(ring), 1.0, delta=0.02)

    # 677 σ 0, a point, two points and a zero-length line are handed back as they came
    def test_nothing_to_smooth_is_left_as_it_is(self):
        line = wavy(50, 20, 2)
        self.assertEqual(smooth.smooth_along(line, 0, False), line)
        self.assertEqual(smooth.smooth_along(line, -1, False), line)
        for short in ([], [(1.0, 2.0)], [(0.0, 0.0), (5.0, 5.0)]):
            self.assertEqual(smooth.smooth_along(short, CELL, False), short)
        still = [(3.0, 3.0)] * 5
        self.assertEqual(smooth.smooth_along(still, CELL, False), still)

    # 677 a step of σ would alias the jitter onto longer waves instead of removing it
    def test_samples_lie_a_third_of_sigma_apart(self):
        out = smooth.resample([(0.0, 0.0), (90.0, 0.0)], CELL / 3, False)
        gaps = {round(b[0] - a[0], 6) for a, b in zip(out, out[1:])}
        self.assertEqual(gaps, {round(CELL / 3, 6)})
        self.assertEqual(out[-1], (90.0, 0.0))

    # 677 the evenly spaced points follow the line through its corners
    def test_resampling_follows_a_corner(self):
        out = smooth.resample([(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)], 1.0, False)
        self.assertEqual(len(out), 21)
        self.assertIn((10.0, 0.0), out)


class ThinTests(unittest.TestCase):
    # 677 the filter's samples are dropped again where a straight run needs none
    def test_a_straight_line_keeps_its_ends_alone(self):
        line = [(float(x), 0.0) for x in range(100)]
        self.assertEqual(smooth.thin(line, 0.01), [(0.0, 0.0), (99.0, 0.0)])

    def test_a_corner_beyond_the_tolerance_stays(self):
        self.assertEqual(smooth.thin([(0, 0), (5, 1), (10, 0)], 0.5), [(0, 0), (5, 1), (10, 0)])
        self.assertEqual(smooth.thin([(0, 0), (5, 0.1), (10, 0)], 0.5), [(0, 0), (10, 0)])

    def test_no_tolerance_thins_nothing(self):
        line = [(0, 0), (1, 0), (2, 0)]
        self.assertEqual(smooth.thin(line, 0), line)

    # 677 a ring's first and last point are one, so thinned whole it fell to two points
    def test_a_ring_is_thinned_in_halves_and_stays_an_area(self):
        ring = [(100 * math.cos(t / 400 * 2 * math.pi), 100 * math.sin(t / 400 * 2 * math.pi)) for t in range(400)]
        ring.append(ring[0])
        out = smooth.smooth_and_thin(ring, CELL, 0.05, True)
        self.assertGreater(len(out), 8)
        self.assertLess(len(out), len(ring) * 3)
        self.assertEqual(out[0], out[-1])
        self.assertAlmostEqual(area(out) / area(ring), 1.0, delta=0.02)

    # 677 thinning keeps a smoothed line from carrying more points than the traced one
    def test_smoothing_with_thinning_adds_no_points(self):
        line = wavy(1000, 200, 20, jitter=1.0)
        self.assertLessEqual(len(smooth.smooth_and_thin(line, CELL, 0.25, False)), len(line))


class CurveTests(unittest.TestCase):
    # 677 smoothing without rounding: the lost commit's sigma without sag divided by zero
    def test_sigma_without_sag_neither_fails_nor_rounds(self):
        line = wavy(300, 50, 4, jitter=1.0)
        out = smooth.curve_line(line, 0.0, CELL)
        self.assertEqual(out[0], line[0])
        self.assertEqual(out[-1], line[-1])
        self.assertLess(len(out), len(line))

    # 677 a closed line given as a line is smoothed as a ring
    def test_a_closed_line_is_smoothed_as_a_ring(self):
        ring = [(50 * math.cos(t / 60 * 2 * math.pi), 50 * math.sin(t / 60 * 2 * math.pi)) for t in range(60)]
        ring.append(ring[0])
        out = smooth.curve_line(ring, 0.05, CELL)
        self.assertEqual(out[0], out[-1])

    # 677 rounding alone is what it was before: sigma 0 changes nothing
    def test_rounding_alone_is_unchanged(self):
        line = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (20.0, 10.0)]
        self.assertEqual(smooth.curve_line(line, 0.05, 0.0), smooth.curve_line(line, 0.05))

    # 677 multi geometries carry sigma to each of their lines and rings
    def test_a_geometry_passes_sigma_to_its_parts(self):
        line = wavy(300, 50, 4, jitter=1.0)
        geom = {"type": "MultiLineString", "coordinates": [line, line]}
        out = smooth.smooth_geometry(geom, 0.0, CELL)
        self.assertEqual(len(out["coordinates"]), 2)
        self.assertLess(len(out["coordinates"][0]), len(line))


class UnitsTests(unittest.TestCase):
    # 677 σ in metres on the ground, as the layer counts: degrees, Mercator metres or metres
    def test_metres_become_the_layer_s_units(self):
        cell = smooth.cell
        self.assertAlmostEqual(smooth.in_layer_units("EPSG:4326", False, cell.M_PER_DEG_LAT), 1.0)
        mercator = smooth.in_layer_units("EPSG:3857", True, 10.0)
        self.assertAlmostEqual(mercator, 10.0 / math.cos(math.radians(cell.DEFAULT_LAT)))
        self.assertEqual(smooth.in_layer_units("EPSG:3035", True, 10.0), 10.0)
        self.assertEqual(smooth.in_layer_units("EPSG:4326", False, 0.0), 0.0)


if __name__ == "__main__":
    unittest.main()
