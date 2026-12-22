"""Seam 6: British National Grid (EPSG:27700, metres) -> WGS84 longitude, latitude.

Expected values are NOT computed by our code: they are the ONS centroid columns (BNG_E, BNG_N and
LONG, LAT) that ONS ships on each feature of the Westminster constituencies (July 2024) BGC file.
Run: PYTHONPATH=src python3 -m pytest -q tests
"""
import math
import unittest

import copy

from votemap.reproject import bng_to_lonlat, reproject_geometry

# name, easting, northing, longitude, latitude   (ONS, constituency centroids)
ONS_POINTS = [
    ("Aldershot",                 484716,  155270, -0.78648,  51.29027),
    ("Brighton Pavilion",         531231,  107527, -0.13704,  50.85238),
    ("Norwich North",             623005,  312297,  1.296274, 52.66252),
    ("St Ives",                   141325,   26415, -5.61722,  50.08141),
    ("Na h-Eileanan an Iar",     126473,  932862, -6.65722,  58.19939),
    ("Orkney and Shetland",       434516, 1180307, -1.37344,  60.50495),
    ("Edinburgh North and Leith", 324350,  675786, -3.21357,  55.96909),
    ("Cardiff West",              311064,  179555, -3.28287,  51.5079),
]


def metres_between(lon1, lat1, lon2, lat2):
    """Haversine distance, independent of the code under test."""
    r = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


class AgainstOnsCentroids(unittest.TestCase):
    def test_every_point_lands_within_10_metres_of_the_ons_longitude_and_latitude(self):
        for name, easting, northing, lon, lat in ONS_POINTS:
            got_lon, got_lat = bng_to_lonlat(easting, northing)
            error = metres_between(got_lon, got_lat, lon, lat)
            self.assertLess(error, 10, f"{name}: {error:.1f} m off ({got_lon}, {got_lat})")


def square(e, n, size):
    """A closed counter-clockwise ring in grid metres."""
    return [[e, n], [e + size, n], [e + size, n + size], [e, n + size], [e, n]]


def all_positions(geometry):
    def walk(c):
        if c and isinstance(c[0], (int, float)):
            yield c
        else:
            for part in c:
                yield from walk(part)
    return list(walk(geometry["coordinates"]))


class WholeGeometries(unittest.TestCase):
    def test_polygon_with_a_hole_keeps_its_structure_and_comes_out_as_lon_lat(self):
        outer = square(484000, 155000, 2000)
        hole = list(reversed(square(484500, 155500, 500)))
        geometry = {"type": "Polygon", "coordinates": [outer, hole]}
        before = copy.deepcopy(geometry)

        result = reproject_geometry(geometry)

        self.assertEqual(geometry, before, "the input geometry must not be modified")
        self.assertEqual(result["type"], "Polygon")
        self.assertEqual([len(r) for r in result["coordinates"]], [5, 5])
        for ring in result["coordinates"]:
            self.assertEqual(ring[0], ring[-1], "rings must stay closed")
        # longitude first: Aldershot is near lon -0.8, lat 51.3. A swapped pair would be (51.3, -0.8).
        for lon, lat in all_positions(result):
            self.assertTrue(-1.0 < lon < -0.5, lon)
            self.assertTrue(51.2 < lat < 51.4, lat)
        # vertex order (the winding direction) is preserved. The ring runs south-west, then
        # south-EAST (same northing, 2 km east), then north-east. Reversed it would go north first.
        sw, se, ne = result["coordinates"][0][:3]
        self.assertTrue(se[0] - sw[0] > 0.01 and abs(se[1] - sw[1]) < 0.001, (sw, se))
        self.assertTrue(ne[0] > sw[0] and ne[1] > sw[1])

    def test_multipolygon_keeps_every_part_and_other_geometry_types_are_refused(self):
        geometry = {"type": "MultiPolygon", "coordinates": [
            [square(484000, 155000, 1000)],
            [square(434000, 1180000, 1000)],     # far away: Shetland
        ]}

        result = reproject_geometry(geometry)

        self.assertEqual(result["type"], "MultiPolygon")
        self.assertEqual(len(result["coordinates"]), 2)
        shetland_lat = result["coordinates"][1][0][0][1]
        self.assertTrue(60.4 < shetland_lat < 60.6, shetland_lat)
        with self.assertRaises(ValueError):
            reproject_geometry({"type": "Point", "coordinates": [484000, 155000]})
        with self.assertRaises(ValueError):   # a position with only one number is not a point
            reproject_geometry({"type": "Polygon", "coordinates": [[[484000]]]})


if __name__ == "__main__":
    unittest.main()
