"""Seam 8: Land Registry Price Paid rows -> clean sales, with every dropped row counted by reason.

Rows are lists of strings exactly as csv.reader gives them (the files have NO header row):
 0 id, 1 price, 2 date "2025-03-14 00:00", 3 postcode, 4 type D/S/T/F/O, 5 new Y/N, 6 tenure F/L,
 7 PAON, 8 SAON, 9 street, 10 locality, 11 town, 12 district, 13 county, 14 category A/B, 15 status A/C/D
Run: PYTHONPATH=src python3 -m pytest -q tests
"""
import unittest
from datetime import date

from votemap.price_paid import parse_price_paid


def ppd(price="412000", when="2025-03-14 00:00", postcode="ZZ99 1AA", ptype="D", category="A",
        status="A", tid="{00000000-0000-0000-0000-000000000001}"):
    return [tid, price, when, postcode, ptype, "N", "F", "1", "", "HIGH STREET", "", "EXAMPLE TOWN",
            "EXAMPLE DISTRICT", "EXAMPLE COUNTY", category, status]


class StandardSales(unittest.TestCase):
    def test_a_standard_sale_becomes_a_clean_sale_and_additional_sales_are_counted_not_kept(self):
        rows = [
            ppd(price="412000", when="2025-03-14 00:00", postcode="ZZ99 1AA", ptype="D"),
            ppd(price="180000", when="2026-09-30 00:00", postcode="ZZ99 2BB", ptype="F", tid="{2}"),
            ppd(price="90000", category="B", tid="{3}"),     # additional: repossession, buy-to-let...
        ]

        result = parse_price_paid(rows)

        self.assertEqual(result.sales, [
            {"postcode": "ZZ99 1AA", "price": 412_000, "date": date(2025, 3, 14), "type": "D"},
            {"postcode": "ZZ99 2BB", "price": 180_000, "date": date(2026, 9, 30), "type": "F"},
        ])
        self.assertEqual(result.dropped, {"category_b": 1})

    def test_the_address_never_leaves_the_parser(self):
        result = parse_price_paid([ppd()])

        self.assertEqual(set(result.sales[0]), {"postcode", "price", "date", "type"})
        self.assertNotIn("HIGH STREET", str(result.sales))
        self.assertNotIn("EXAMPLE TOWN", str(result.sales))


class BadRows(unittest.TestCase):
    def test_every_kind_of_bad_row_is_counted_by_reason_and_none_crashes_or_vanishes(self):
        rows = [
            ppd(tid="{ok}"),
            ["{short}", "100000", "2025-03-14 00:00"],                      # truncated row
            [],                                                              # empty row
            ppd(price="", tid="{p1}"), ppd(price="abc", tid="{p2}"), ppd(price="0", tid="{p3}"),
            ppd(price="-5", tid="{p4}"), ppd(price="250000.50", tid="{p5}"), ppd(price="£250,000", tid="{p6}"),
            ppd(when="", tid="{d1}"), ppd(when="not a date", tid="{d2}"),
            ppd(when="2025-13-45 00:00", tid="{d3}"), ppd(when="21/03/2025 00:00", tid="{d4}"),
            ppd(status="D", tid="{del}"),                                    # deleted record
            ppd(category="X", tid="{c1}"), ppd(category="", tid="{c2}"),
        ]

        result = parse_price_paid(rows)

        self.assertEqual(len(result.sales), 1)
        self.assertEqual(result.dropped, {
            "malformed_row": 2, "bad_price": 6, "bad_date": 4, "deleted": 1, "unknown_category": 2,
        })
        self.assertEqual(len(result.sales) + sum(result.dropped.values()), len(rows),
                         "every row must be kept or counted as dropped")

    def test_rows_just_short_of_the_category_column_are_malformed_not_a_crash(self):
        rows = [ppd()[:14], ppd()[:10], ppd()[:1]]     # 14, 10 and 1 columns: no category column

        result = parse_price_paid(rows)

        self.assertEqual(result.sales, [])
        self.assertEqual(result.dropped, {"malformed_row": 3})

    def test_prices_made_of_non_ascii_digit_characters_are_bad_prices_not_crashes_or_numbers(self):
        # '²' passes str.isdigit() but int('²') raises; full-width '１２３' passes both and would
        # silently become 123. Neither is a price in the Land Registry file.
        rows = [ppd(price="²", tid="{a}"), ppd(price="１２３", tid="{b}"), ppd(price="٣٤٥", tid="{c}")]

        result = parse_price_paid(rows)

        self.assertEqual(result.sales, [])
        self.assertEqual(result.dropped, {"bad_price": 3})

    def test_a_row_with_two_faults_is_counted_once(self):
        result = parse_price_paid([ppd(price="abc", when="garbage")])

        self.assertEqual(sum(result.dropped.values()), 1)
        self.assertEqual(result.sales, [])

    def test_rows_without_the_status_column_are_accepted(self):
        row = ppd()[:15]     # 15 columns: no record status

        result = parse_price_paid([row])

        self.assertEqual(len(result.sales), 1)
        self.assertEqual(result.dropped, {})


if __name__ == "__main__":
    unittest.main()
