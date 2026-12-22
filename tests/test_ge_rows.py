"""Seam 3b: Commons Library candidacies.csv rows -> per-constituency candidates for shade_constituency.

Rows use the file's real column names; every value is a string, as csv.DictReader gives it.
Run: PYTHONPATH=src python3 -m pytest -q tests
"""
import unittest

from votemap.ge_rows import constituency_candidates
from votemap.shading import shade_constituency


def row(code="E14000001", name="Aldershot", party="Labour", votes="1000", adjunct="",
        speaker="false", independent="false", aggregate="false"):
    return {
        "Constituency geographic code": code,
        "Constituency name": name,
        "Main party name": party,
        "Adjunct party name": adjunct,
        "Candidate vote count": votes,
        "Candidate is standing as Commons Speaker": speaker,
        "Candidate is standing as independent": independent,
        "Candidate is notional political party aggregate": aggregate,
    }


class RowsToCandidates(unittest.TestCase):
    def test_groups_by_code_parses_votes_and_labels_speaker_independent_and_co_op_correctly(self):
        rows = [
            row(code="A", party="Labour", adjunct="Co-operative Party", votes="17838"),
            row(code="A", party="Reform UK", votes="7484"),
            row(code="B", party="", votes="20000", speaker="true"),            # the Speaker: no party
            row(code="B", party="", votes="9000", independent="true"),         # an independent: no party
            row(code="B", party="Green Party", votes="3000"),
        ]

        result = constituency_candidates(rows)

        self.assertEqual(result.seats["A"]["candidates"], [
            {"party": "Labour", "votes": 17838}, {"party": "Reform UK", "votes": 7484}])
        self.assertEqual(result.seats["B"]["candidates"], [
            {"party": "Speaker", "votes": 20000}, {"party": "Independent", "votes": 9000},
            {"party": "Green Party", "votes": 3000}])
        self.assertEqual(result.seats["A"]["name"], "Aldershot")
        self.assertEqual(result.problems, {})

    def test_feeds_shade_constituency_so_the_speakers_seat_is_neutral_not_a_party_colour(self):
        rows = [row(code="C", name="Chorley", party="", votes="25000", speaker="true"),
                row(code="C", name="Chorley", party="Conservative", votes="10000")]

        seat = constituency_candidates(rows).seats["C"]
        shaded = shade_constituency(seat["candidates"])

        self.assertEqual(shaded["winner"], "Speaker")
        self.assertEqual(shaded["status"], "won")
        # a neutral colour, not Conservative blue (#0087DC) or Labour red
        self.assertEqual(shaded["colour"], "#6D6D6D")


class UntidyCodes(unittest.TestCase):
    def test_a_code_with_stray_spaces_is_the_same_seat_not_a_second_one(self):
        rows = [row(code="E14000001", party="Labour", votes="600"),
                row(code=" E14000001 ", party="Reform UK", votes="400")]

        result = constituency_candidates(rows)

        self.assertEqual(list(result.seats), ["E14000001"])
        self.assertEqual(len(result.seats["E14000001"]["candidates"]), 2)


class BadRows(unittest.TestCase):
    def test_a_seat_with_several_bad_counts_is_reported_once_not_once_per_row(self):
        rows = [row(code="BAD", votes="x"), row(code="BAD", votes="y"), row(code="BAD", votes="")]

        result = constituency_candidates(rows)

        self.assertEqual(result.seats, {})
        self.assertEqual(result.problems, {"bad_votes": ["BAD"]})

    def test_a_seat_with_an_unreadable_vote_count_is_left_out_whole_and_reported(self):
        rows = [
            row(code="OK", votes="500"),
            row(code="BAD", party="Labour", votes="900"),
            row(code="BAD", party="Conservative", votes="n/a"),     # one bad count spoils the seat
            row(code="BLANK", votes=""),
            row(code="NEG", votes="-5"),
        ]

        result = constituency_candidates(rows)

        self.assertEqual(list(result.seats), ["OK"])
        self.assertEqual(result.problems, {"bad_votes": ["BAD", "BLANK", "NEG"]})

    def test_rows_with_no_constituency_code_and_notional_aggregates_are_not_candidates(self):
        rows = [
            row(code="OK", votes="500"),
            row(code="", votes="100"),
            row(code="OK", party="Conservative", votes="9999", aggregate="true"),   # not a person
        ]

        result = constituency_candidates(rows)

        self.assertEqual(result.seats["OK"]["candidates"], [{"party": "Labour", "votes": 500}])
        self.assertEqual(result.problems, {"no_code": 1})


if __name__ == "__main__":
    unittest.main()
