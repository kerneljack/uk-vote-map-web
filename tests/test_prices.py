"""Seam 2: assigned sales -> median price per area over the last 12 months.

Run: PYTHONPATH=src python3 -m unittest discover -s tests -v
"""
import unittest
from datetime import date

from votemap.prices import median_price_by_area

AS_OF = date(2026, 9, 30)


def sale(price, when):
    return {"price": price, "date": when}


class TwelveMonthWindow(unittest.TestCase):
    def test_window_is_the_12_months_ending_as_of_with_exact_edges(self):
        # In-window prices are 100k..1M (10 sales); the median is the mean of 500k and 600k.
        in_window = [sale(p * 100_000, date(2026, 1, 15)) for p in range(1, 11)]
        in_window[0] = sale(100_000, date(2025, 10, 1))   # first day of the window: counts
        in_window[9] = sale(1_000_000, AS_OF)             # last day: counts
        outside = [
            sale(99_000_000, date(2025, 9, 30)),   # exactly 12 months before as_of: out
            sale(99_000_000, date(2026, 10, 1)),   # the day after as_of: out
        ]
        assigned = [(s, "E14001") for s in in_window + outside]

        result = median_price_by_area(assigned, as_of=AS_OF)

        self.assertEqual(result["E14001"], {"median": 550_000, "count": 10})


class MedianBehaviour(unittest.TestCase):
    def test_one_mansion_sale_does_not_drag_the_value_unlike_a_mean(self):
        when = date(2026, 3, 1)
        prices = [200_000] * 9 + [50_000_000]   # mean would be 5.18m; median is 200k
        assigned = [(sale(p, when), "A") for p in prices]

        result = median_price_by_area(assigned, as_of=AS_OF)

        self.assertEqual(result["A"]["median"], 200_000)

    def test_input_order_does_not_matter(self):
        when = date(2026, 3, 1)
        # The unsorted middle is 300k in this order and 700k reversed; the true median is 500k.
        prices = [100_000, 900_000, 300_000, 700_000, 500_000]
        forward = [(sale(p, when), "A") for p in prices]

        a = median_price_by_area(forward, as_of=AS_OF, min_sales=1)
        b = median_price_by_area(forward[::-1], as_of=AS_OF, min_sales=1)

        self.assertEqual(a, b)
        self.assertEqual(a["A"]["median"], 500_000)

    def test_even_count_with_half_pound_median_rounds_half_up_consistently(self):
        when = date(2026, 3, 1)
        # medians 100,000.5 and 100,001.5 -> half up gives 100,001 and 100,002.
        # Python's round() would give 100,000 and 100,002 (halves to even): inconsistent.
        low = [(sale(p, when), "L") for p in (100_000, 100_001)]
        high = [(sale(p, when), "H") for p in (100_001, 100_002)]

        result = median_price_by_area(low + high, as_of=AS_OF, min_sales=1)

        self.assertEqual(result["L"]["median"], 100_001)
        self.assertEqual(result["H"]["median"], 100_002)


class LeapDay(unittest.TestCase):
    def test_as_of_29_february_does_not_crash_and_window_starts_1_march_prior_year(self):
        as_of = date(2028, 2, 29)
        assigned = [
            (sale(111_000, date(2027, 2, 28)), "A"),   # before the window
            (sale(222_000, date(2027, 3, 1)), "A"),    # first day of the window
            (sale(333_000, date(2028, 2, 29)), "A"),   # as_of itself
        ]

        result = median_price_by_area(assigned, as_of=as_of, min_sales=1)

        self.assertEqual(result["A"], {"median": 277_500, "count": 2})


class WindowStartForMonthEnds(unittest.TestCase):
    def test_a_month_end_as_of_starts_on_the_first_of_the_month_after_the_same_month_a_year_earlier(self):
        from votemap.prices import window_start

        cases = [
            (date(2026, 9, 30), date(2025, 10, 1)),
            (date(2026, 4, 30), date(2025, 5, 1)),
            (date(2026, 12, 31), date(2026, 1, 1)),
            (date(2026, 1, 31), date(2025, 2, 1)),
            (date(2028, 2, 29), date(2027, 3, 1)),      # leap day as_of
            (date(2025, 2, 28), date(2024, 3, 1)),      # month end, but the year before was a leap year: NOT 29 Feb 2024
            (date(2029, 2, 28), date(2028, 3, 1)),
            (date(2027, 2, 28), date(2026, 3, 1)),
        ]
        for as_of, expected in cases:
            self.assertEqual(window_start(as_of), expected, as_of)

    def test_a_mid_month_as_of_still_starts_the_day_after_the_same_day_a_year_earlier(self):
        from votemap.prices import window_start

        self.assertEqual(window_start(date(2026, 9, 15)), date(2025, 9, 16))
        self.assertEqual(window_start(date(2026, 9, 29)), date(2025, 9, 30))     # the day before a month end
        self.assertEqual(window_start(date(2028, 2, 28)), date(2027, 3, 1))      # Feb 28 is mid-month in a leap year

    def test_a_sale_on_29_february_is_outside_a_window_that_ends_on_28_february_the_next_year_but_one(self):
        assigned = [(sale(111_000, date(2024, 2, 29)), "A"), (sale(222_000, date(2024, 3, 1)), "A"),
                    (sale(333_000, date(2025, 2, 28)), "A")]

        result = median_price_by_area(assigned, as_of=date(2025, 2, 28), min_sales=1)

        self.assertEqual(result["A"], {"median": 277_500, "count": 2})     # 29 Feb 2024 is 12 months and a day too early


class MinimumSalesCutoff(unittest.TestCase):
    def test_under_ten_sales_hides_the_median_but_keeps_the_count(self):
        def area_sales(area, n, price=300_000, when=date(2026, 3, 1)):
            return [(sale(price, when), area) for _ in range(n)]

        assigned = (
            area_sales("NINE", 9, price=1_000_000)       # one short: no median
            + area_sales("TEN", 10, price=200_000)       # exactly enough
            + area_sales("STALE", 12, when=date(2024, 1, 1))  # only old sales
        )

        result = median_price_by_area(assigned, as_of=AS_OF)

        self.assertEqual(result["NINE"], {"median": None, "count": 9})
        self.assertEqual(result["TEN"], {"median": 200_000, "count": 10})
        self.assertEqual(result["STALE"], {"median": None, "count": 0})

    def test_cutoff_is_configurable(self):
        assigned = [(sale(100_000 * p, date(2026, 3, 1)), "A") for p in (1, 2, 3)]

        self.assertEqual(
            median_price_by_area(assigned, as_of=AS_OF, min_sales=3)["A"],
            {"median": 200_000, "count": 3},
        )
        self.assertEqual(
            median_price_by_area(assigned, as_of=AS_OF, min_sales=4)["A"],
            {"median": None, "count": 3},
        )


if __name__ == "__main__":
    unittest.main()
