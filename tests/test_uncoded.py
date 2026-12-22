"""Seam 7: ballots that have no gss code -> a county-division code, matched by name WITHIN the same county.

divisions: [{"code", "name", "county"}] (the county is worked out separately from the boundaries)
ballots:   [{"ballot_paper_id", "organisation_name", "post_label"}]
Run: PYTHONPATH=src python3 -m pytest -q tests
"""
import unittest

from votemap.uncoded import assign_division_codes


def division(code, name, county):
    return {"code": code, "name": name, "county": county}


def ballot(ballot_id, org, label):
    return {"ballot_paper_id": ballot_id, "organisation_name": org, "post_label": label}


class MatchByNameWithinCounty(unittest.TestCase):
    def test_same_name_in_two_counties_goes_to_the_ballots_own_county(self):
        divisions = [
            division("E58000001", "St Mary's ED", "Norfolk"),
            division("E58000002", "St Mary's ED", "Suffolk"),
        ]
        ballots = [
            ballot("local.suffolk.st-marys.2026-05-07", "Suffolk County Council", "St Mary's"),
            ballot("local.norfolk.st-marys.2026-05-07", "Norfolk County Council", "St Mary's"),
        ]

        result = assign_division_codes(ballots, divisions, taken_codes=set())

        self.assertEqual(result.assigned, {
            "local.suffolk.st-marys.2026-05-07": "E58000002",
            "local.norfolk.st-marys.2026-05-07": "E58000001",
        })
        self.assertEqual(result.problems, {})

    def test_case_punctuation_ed_suffix_and_ampersand_do_not_break_a_match(self):
        divisions = [
            division("E58000010", "Harlow Parndon and Toddbrook ED", "Essex"),
            division("E58000011", "Hatfield Peverel & Witham Rural ED", "Essex"),
            division("E58000012", "Saint Osyth", "Essex"),
        ]
        ballots = [
            ballot("b1", "Essex County Council", "Harlow Parndon & Toddbrook"),
            ballot("b2", "Essex County Council", "hatfield  peverel and witham rural"),
            ballot("b3", "Essex County Council", "Saint-Osyth"),
        ]

        result = assign_division_codes(ballots, divisions, taken_codes=set())

        self.assertEqual(result.assigned, {"b1": "E58000010", "b2": "E58000011", "b3": "E58000012"})


class NameNormalisationEdgeCases(unittest.TestCase):
    def test_a_division_whose_name_is_only_the_ed_suffix_never_matches_a_blank_label(self):
        divisions = [division("E58000060", "ED", "Norfolk")]
        ballots = [ballot("blank", "Norfolk County Council", "")]

        result = assign_division_codes(ballots, divisions, taken_codes=set())

        self.assertEqual(result.assigned, {})
        self.assertEqual(result.problems, {"no_match": ["blank"]})

    def test_ed_is_only_dropped_as_the_last_word_not_from_the_middle_of_a_name(self):
        divisions = [
            division("E58000070", "Ed Cross ED", "Norfolk"),
            division("E58000071", "Cross ED", "Norfolk"),
        ]
        ballots = [
            ballot("plain", "Norfolk County Council", "Cross"),
            ballot("with-ed", "Norfolk County Council", "Ed Cross"),
        ]

        result = assign_division_codes(ballots, divisions, taken_codes=set())

        self.assertEqual(result.assigned, {"plain": "E58000071", "with-ed": "E58000070"})
        self.assertEqual(result.problems, {})


class NeverGuess(unittest.TestCase):
    def test_no_match_and_unknown_county_and_blank_name_are_reported_not_assigned(self):
        divisions = [division("E58000020", "Abbey ED", "Norfolk")]
        ballots = [
            ballot("nomatch", "Norfolk County Council", "Nowhere"),
            ballot("surrey", "East Surrey Council", "Abbey"),          # no divisions for this council
            ballot("blank", "Norfolk County Council", "  "),
            ballot("nolabel", "Norfolk County Council", ""),
        ]

        result = assign_division_codes(ballots, divisions, taken_codes=set())

        self.assertEqual(result.assigned, {})
        self.assertEqual(result.problems, {
            "no_match": ["nomatch", "surrey", "blank", "nolabel"],
        })

    def test_an_ambiguous_name_inside_one_county_is_reported_and_neither_division_is_picked(self):
        divisions = [
            division("E58000030", "Castle ED", "Suffolk"),
            division("E58000031", "Castle ED", "Suffolk"),
        ]
        ballots = [ballot("castle", "Suffolk County Council", "Castle")]

        for order in (divisions, divisions[::-1]):
            result = assign_division_codes(ballots, order, taken_codes=set())
            self.assertEqual(result.assigned, {})
            self.assertEqual(result.problems, {"ambiguous": ["castle"]})

    def test_a_code_that_already_has_a_coded_result_is_never_overwritten(self):
        divisions = [division("E58000040", "Abbey ED", "Norfolk")]
        ballots = [ballot("abbey", "Norfolk County Council", "Abbey")]

        result = assign_division_codes(ballots, divisions, taken_codes={"E58000040"})

        self.assertEqual(result.assigned, {})
        self.assertEqual(result.problems, {"code_already_used": ["abbey"]})

    def test_two_ballots_for_the_same_ward_both_get_its_code_so_a_rerun_can_replace_a_cancelled_poll(self):
        # Real data: a cancelled May poll and its June re-run (Chelmsford Springfield) are two
        # ballots with the same name in the same county. They are one ward polled twice.
        divisions = [division("E58000050", "Abbey ED", "Norfolk")]
        ballots = [
            ballot("local.norfolk.abbey.2026-05-07", "Norfolk County Council", "Abbey"),
            ballot("local.norfolk.abbey.2026-06-18", "Norfolk County Council", "ABBEY"),
        ]

        result = assign_division_codes(ballots, divisions, taken_codes=set())

        self.assertEqual(result.assigned, {
            "local.norfolk.abbey.2026-05-07": "E58000050",
            "local.norfolk.abbey.2026-06-18": "E58000050",
        })
        self.assertEqual(result.problems, {})


if __name__ == "__main__":
    unittest.main()
