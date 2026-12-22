"""Seam 1: sales + postcode lookup -> each sale assigned to an area.

Run: PYTHONPATH=src python3 -m unittest discover -s tests -v
"""
import unittest

from votemap.join import join_sales_to_areas


def sale(postcode, price=250_000):
    return {"postcode": postcode, "price": price}


class MessyPostcodeFormats(unittest.TestCase):
    def test_matches_regardless_of_case_spacing_and_whitespace(self):
        lookup = {"SW1A 1AA": "E14001", "M1 1AE": "E14002", "B33 8TH": "E14003"}
        sales = [
            sale("sw1a1aa"),        # lowercase, no space
            sale("  M1   1AE "),    # padded, doubled inner space
            sale("b33\t8th"),       # tab inside
        ]

        result = join_sales_to_areas(sales, lookup)

        self.assertEqual(
            [area for _, area in result.assigned],
            ["E14001", "E14002", "E14003"],
        )
        self.assertEqual(result.unmatched, [])


class UnusablePostcodes(unittest.TestCase):
    def test_blank_none_short_and_unknown_are_reported_not_dropped_or_crashing(self):
        lookup = {"SW1A 1AA": "E14001"}
        bad = [sale(""), sale(None), sale("   "), sale("A1"), sale("ZZ99 9ZZ")]
        good = sale("SW1A 1AA")

        result = join_sales_to_areas(bad + [good], lookup)

        self.assertEqual(result.assigned, [(good, "E14001")])
        self.assertEqual(result.unmatched, bad)  # same sales, same order


class PostcodeLengthBoundaries(unittest.TestCase):
    def test_shortest_and_longest_real_formats_match_but_one_off_either_end_does_not(self):
        lookup = {"M1 1AA": "E1", "SW1A 1AA": "E2"}  # 5 and 7 chars compact
        # 4 chars ("M11A") and 8 chars ("SW1A1AAX") cannot be UK postcodes
        sales = [sale("M11AA"), sale("SW1A1AA"), sale("M11A"), sale("SW1A1AAX")]

        result = join_sales_to_areas(sales, lookup)

        self.assertEqual([a for _, a in result.assigned], ["E1", "E2"])
        self.assertEqual(result.unmatched_by_reason, {"invalid_postcode": 2})


class UntidyLookupKeys(unittest.TestCase):
    def test_lookup_keys_in_any_format_still_match_tidy_and_untidy_sales(self):
        lookup = {"sw1a1aa": "E1", "M1  1AE": "E2"}  # as a messy real file might hold them

        result = join_sales_to_areas([sale("SW1A 1AA"), sale("m11ae")], lookup)

        self.assertEqual([a for _, a in result.assigned], ["E1", "E2"])


class NorthernIrelandExcluded(unittest.TestCase):
    def test_bt_postcodes_are_never_assigned_even_when_the_lookup_has_them(self):
        # NI postcode data has its own licence (internal business use only): never use it.
        lookup = {"BT1 1AA": "N06000001", "bt92 8ab": "N06000002", "BA1 1AA": "E14009"}
        sales = [sale("BT1 1AA"), sale("bt928ab"), sale(" Bt7  1NN "), sale("BA1 1AA")]

        result = join_sales_to_areas(sales, lookup)

        # BA1 (Bath) starts with B-A, not BT, so it must still match.
        self.assertEqual([a for _, a in result.assigned], ["E14009"])
        self.assertEqual(result.unmatched_by_reason, {"northern_ireland": 3})
        # No NI area code may leak into the output under any circumstance.
        self.assertFalse(any(a.startswith("N") for _, a in result.assigned))


class UnmatchedReasons(unittest.TestCase):
    def test_counts_each_kind_of_miss_separately_and_all_sales_are_accounted_for(self):
        lookup = {"SW1A 1AA": "E14001", "G1 1AA": None}  # G1 1AA: known, but no area
        sales = [
            sale("SW1A 1AA"),
            sale("G1 1AA"), sale("g11aa"),     # in lookup, no area
            sale("ZZ99 9ZZ"),                  # not in lookup
            sale(None), sale("A1"),            # not a postcode at all
        ]

        result = join_sales_to_areas(sales, lookup)

        self.assertEqual(
            result.unmatched_by_reason,
            {"no_area": 2, "not_in_lookup": 1, "invalid_postcode": 2},
        )
        self.assertEqual(len(result.assigned) + len(result.unmatched), len(sales))


if __name__ == "__main__":
    unittest.main()
