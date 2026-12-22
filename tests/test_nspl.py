"""Seam 10a: a raw NSPL row (strings, as csv.DictReader gives) -> a clean postcode record.

Real quirks (checked against NSPL_AUG_2026): "no area" is a placeholder like S99999999, not blank; grid
references are strings, sometimes with a leading zero ("0801193"); doterm is blank for live postcodes;
a postcode can appear twice (terminated and re-used), and the live record must win.
Run: PYTHONPATH=src python3 -m pytest -q tests
"""
import unittest

from votemap.nspl import load_postcodes, postcode_record


def nspl(pcds="ZZ99 1AA", doterm="", wd="E05012345", pcon="E14001234", ced="E58000123",
         east="435000", north="210000"):
    return {"pcds": pcds, "doterm": doterm, "wd26cd": wd, "pcon24cd": pcon, "ced25cd": ced,
            "east1m": east, "north1m": north}


class OneRecord(unittest.TestCase):
    def test_codes_grid_references_and_live_flag_are_cleaned_up(self):
        record = postcode_record(nspl(pcds=" zz99 1aa ", east="435000", north="0801193"))

        self.assertEqual(record, {
            "postcode": "ZZ99 1AA", "ward": "E05012345", "constituency": "E14001234",
            "division": "E58000123", "easting": 435000, "northing": 801193, "live": True,
        })

    def test_placeholders_and_blanks_become_none_and_terminated_postcodes_are_not_live(self):
        record = postcode_record(nspl(doterm="199606", wd="S99999999", pcon="E99999999",
                                      ced="W99999999", east="", north="abc"))

        self.assertIsNone(record["ward"])
        self.assertIsNone(record["constituency"])
        self.assertIsNone(record["division"])
        self.assertIsNone(record["easting"])
        self.assertIsNone(record["northing"])
        self.assertFalse(record["live"])

    def test_blank_codes_are_none_not_empty_strings_and_stray_spaces_are_trimmed(self):
        blank = postcode_record(nspl(wd="", pcon="   ", ced=""))
        padded = postcode_record(nspl(wd=" E05000001 ", pcon="\tE14000001\n", ced=" E58000001"))

        self.assertEqual((blank["ward"], blank["constituency"], blank["division"]), (None, None, None))
        self.assertEqual((padded["ward"], padded["constituency"], padded["division"]),
                         ("E05000001", "E14000001", "E58000001"))

    def test_a_termination_date_of_only_spaces_still_means_live(self):
        self.assertTrue(postcode_record(nspl(doterm="   "))["live"])

    def test_a_real_code_that_merely_ends_in_99_is_not_mistaken_for_a_placeholder(self):
        record = postcode_record(nspl(wd="E05009999", pcon="E14000099", ced="E58099999"))

        self.assertEqual((record["ward"], record["constituency"], record["division"]),
                         ("E05009999", "E14000099", "E58099999"))

    def test_an_unusable_postcode_gives_no_record(self):
        for bad in ("", "  ", "A1", "NOT A POSTCODE AT ALL"):
            self.assertIsNone(postcode_record(nspl(pcds=bad)), bad)


class LoadingMany(unittest.TestCase):
    def test_only_wanted_postcodes_are_kept_and_a_live_record_beats_a_terminated_one(self):
        rows = [
            nspl(pcds="AA1 1AA", doterm="199901", wd="E05000001"),     # terminated, listed first
            nspl(pcds="AA1 1AA", doterm="", wd="E05000002"),           # live: must win
            nspl(pcds="BB2 2BB", wd="E05000003"),
            nspl(pcds="CC3 3CC", wd="E05000004"),                      # not wanted
            nspl(pcds="DD4 4DD", doterm="200001", wd="E05000005"),
            nspl(pcds="DD4 4DD", doterm="200101", wd="E05000006"),     # two terminated: first stays
        ]

        result = load_postcodes(rows, wanted={"AA1 1AA", "BB2 2BB", "DD4 4DD"})

        self.assertEqual(set(result), {"AA1 1AA", "BB2 2BB", "DD4 4DD"})
        self.assertEqual(result["AA1 1AA"]["ward"], "E05000002")
        self.assertTrue(result["AA1 1AA"]["live"])
        self.assertEqual(result["DD4 4DD"]["ward"], "E05000005")

    def test_the_live_record_wins_whichever_order_the_rows_come_in(self):
        live, dead = nspl(pcds="AA1 1AA", wd="E05000002"), nspl(pcds="AA1 1AA", doterm="1999", wd="E05000001")

        for rows in ([live, dead], [dead, live]):
            self.assertEqual(load_postcodes(rows, wanted={"AA1 1AA"})["AA1 1AA"]["ward"], "E05000002")


if __name__ == "__main__":
    unittest.main()
