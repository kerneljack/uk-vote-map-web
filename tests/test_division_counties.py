"""Seam 7b: which county polygon contains each division's centroid?

divisions: [{"code", "name", "easting", "northing"}]   counties: [{"name", "geometry"}] (GeoJSON, grid metres)
Run: PYTHONPATH=src python3 -m pytest -q tests
"""
import unittest

from votemap.division_counties import divisions_with_county


def box(e, n, size):
    return [[e, n], [e + size, n], [e + size, n + size], [e, n + size], [e, n]]


def polygon(*rings):
    return {"type": "Polygon", "coordinates": list(rings)}


def division(code, e, n):
    return {"code": code, "name": code, "easting": e, "northing": n}


class CountyOfEachDivision(unittest.TestCase):
    def test_each_centroid_gets_the_county_that_contains_it(self):
        counties = [
            {"name": "Norfolk", "geometry": polygon(box(0, 0, 100))},
            {"name": "Suffolk", "geometry": polygon(box(100, 0, 100))},
        ]
        divisions = [division("A", 50, 50), division("B", 150, 50)]

        result = divisions_with_county(divisions, counties)

        self.assertEqual([(d["code"], d["county"]) for d in result.divisions],
                         [("A", "Norfolk"), ("B", "Suffolk")])
        self.assertEqual(result.problems, {})
        self.assertEqual(divisions[0].get("county"), None, "the input must not be modified")

    def test_a_centroid_in_no_county_or_in_two_counties_is_reported_not_assigned(self):
        counties = [
            {"name": "Norfolk", "geometry": polygon(box(0, 0, 100))},
            {"name": "Overlap", "geometry": polygon(box(50, 0, 100))},
        ]
        divisions = [
            division("OUTSIDE", 500, 500),
            division("BOTH", 75, 50),        # inside Norfolk and Overlap
            division("OK", 10, 10),          # Norfolk only
        ]

        result = divisions_with_county(divisions, counties)

        self.assertEqual([d["code"] for d in result.divisions], ["OK"])
        self.assertEqual(result.problems, {"no_county": ["OUTSIDE"], "several_counties": ["BOTH"]})

    def test_a_centroid_in_a_hole_of_a_county_is_not_in_that_county(self):
        donut = polygon(box(0, 0, 100), list(reversed(box(40, 40, 20))))
        counties = [{"name": "Donut", "geometry": donut}]
        divisions = [division("HOLE", 50, 50), division("RING", 10, 10)]

        result = divisions_with_county(divisions, counties)

        self.assertEqual([(d["code"], d["county"]) for d in result.divisions], [("RING", "Donut")])
        self.assertEqual(result.problems, {"no_county": ["HOLE"]})


if __name__ == "__main__":
    unittest.main()
