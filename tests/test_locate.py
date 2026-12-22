"""Seam 9: sales with grid coordinates + area polygons -> each sale assigned to the area containing it.

sales: [{"easting", "northing", ...}] (British National Grid metres)   areas: [{"code", "geometry"}] (GeoJSON, grid metres)
Run: PYTHONPATH=src python3 -m pytest -q tests
"""
import time
import unittest

from votemap.locate import assign_by_location


def box(e, n, size):
    return [[e, n], [e + size, n], [e + size, n + size], [e, n + size], [e, n]]


def area(code, *rings):
    return {"code": code, "geometry": {"type": "Polygon", "coordinates": list(rings)}}


def sale(e, n, price=100_000):
    return {"easting": e, "northing": n, "price": price}


class WhichAreaContainsTheSale(unittest.TestCase):
    def test_each_sale_goes_to_the_area_containing_it_and_input_order_is_kept(self):
        areas = [area("WEST", box(0, 0, 100)), area("EAST", box(200, 0, 100))]
        sales = [sale(250, 50, 1), sale(10, 10, 2), sale(299, 99, 3), sale(1, 99, 4)]

        result = assign_by_location(sales, areas)

        self.assertEqual([(s["price"], code) for s, code in result.assigned],
                         [(1, "EAST"), (2, "WEST"), (3, "EAST"), (4, "WEST")])
        self.assertEqual(result.unmatched_by_reason, {})

    def test_a_multipolygon_area_matches_in_any_of_its_parts(self):
        islands = {"code": "ISLES", "geometry": {"type": "MultiPolygon",
                                                 "coordinates": [[box(0, 0, 10)], [box(1000, 1000, 10)]]}}

        result = assign_by_location([sale(5, 5), sale(1005, 1005), sale(500, 500)], [islands])

        self.assertEqual([code for _, code in result.assigned], ["ISLES", "ISLES"])
        self.assertEqual(result.unmatched_by_reason, {"outside_all_areas": 1})


class BoundariesAndHoles(unittest.TestCase):
    def test_edge_of_one_area_is_inside_it_and_a_shared_edge_is_reported_as_ambiguous(self):
        areas = [area("A", box(0, 0, 100)), area("B", box(100, 0, 100))]   # A and B share x = 100
        sales = [sale(0, 50, 1),        # outer edge of A only: inside A
                 sale(100, 50, 2),      # the shared edge: could be either
                 sale(100, 0, 3),       # the shared corner of the bottom edge
                 sale(200, 100, 4)]     # outer corner of B only

        result = assign_by_location(sales, areas)

        self.assertEqual([(s["price"], code) for s, code in result.assigned], [(1, "A"), (4, "B")])
        self.assertEqual(result.unmatched_by_reason, {"several_areas": 2})

    def test_overlapping_areas_are_several_areas_not_outside_and_a_hole_is_outside(self):
        areas = [
            area("BIG", box(0, 0, 100)),
            area("OVERLAP", box(50, 0, 100)),
            area("DONUT", box(1000, 0, 100), list(reversed(box(1040, 40, 20)))),
        ]
        sales = [sale(75, 50, 1),        # in BIG and OVERLAP
                 sale(10, 10, 2),        # BIG only
                 sale(1050, 50, 3),      # in the hole of DONUT
                 sale(1010, 10, 4),      # in the ring of DONUT
                 sale(5000, 5000, 5)]    # nowhere

        result = assign_by_location(sales, areas)

        self.assertEqual([(s["price"], code) for s, code in result.assigned], [(2, "BIG"), (4, "DONUT")])
        self.assertEqual(result.unmatched_by_reason,
                         {"several_areas": 1, "outside_all_areas": 2})


class ScaleAndSpeed(unittest.TestCase):
    def test_many_points_across_many_areas_are_all_right_and_fast_enough_for_real_data(self):
        import random
        rng = random.Random(20261114)
        areas = [area(f"{i}-{j}", box(i * 100, j * 100, 100)) for i in range(20) for j in range(20)]
        # 60,000 points: 90% inside the 2000 x 2000 grid, 10% outside. Fractions avoid every edge.
        sales = []
        for k in range(60_000):
            inside = rng.random() < 0.9
            x = rng.uniform(0, 2000) if inside else rng.uniform(2100, 3000)
            y = rng.uniform(0, 2000)
            sales.append(sale(x + 0.123, y + 0.456, k))
        started = time.time()

        result = assign_by_location(sales, areas)

        self.assertLess(time.time() - started, 15, "brute force would take minutes on the real data")
        # independent expected answer: the grid cell is just floor(x / 100), floor(y / 100)
        expected_inside = [s for s in sales if s["easting"] < 2000 and s["northing"] < 2000]
        self.assertEqual(len(result.assigned), len(expected_inside))
        for s, code in result.assigned:
            self.assertEqual(code, f"{int(s['easting'] // 100)}-{int(s['northing'] // 100)}")
        self.assertEqual(result.unmatched_by_reason, {"outside_all_areas": len(sales) - len(expected_inside)})


class MissingCoordinates(unittest.TestCase):
    def test_a_boolean_is_not_a_coordinate_even_though_python_treats_true_as_1(self):
        areas = [area("TINY", box(0, 0, 5))]     # contains (1, 1), which is what True, True would mean

        result = assign_by_location([sale(True, True), sale(False, 2)], areas)

        self.assertEqual(result.assigned, [])
        self.assertEqual(result.unmatched_by_reason, {"no_coordinates": 2})

    def test_sales_without_usable_coordinates_are_counted_separately_and_never_crash(self):
        areas = [area("A", box(0, 0, 100))]
        nan = float("nan")
        sales = [sale(10, 10, 1), sale(None, 10, 2), sale(10, None, 3), sale(nan, 10, 4),
                 sale("", 10, 5), sale("abc", 10, 6), {"price": 7}]            # last one: keys missing

        result = assign_by_location(sales, areas)

        self.assertEqual([s["price"] for s, _ in result.assigned], [1])
        self.assertEqual(result.unmatched_by_reason, {"no_coordinates": 6})
        self.assertEqual(len(result.assigned) + sum(result.unmatched_by_reason.values()), len(sales))


if __name__ == "__main__":
    unittest.main()
