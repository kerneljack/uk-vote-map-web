"""Seam 3: one constituency's candidates -> winner, margin and map colour.

Run: PYTHONPATH=src python3 -m unittest discover -s tests -v
"""
import unittest

from votemap.shading import shade_constituency


def cands(*pairs):
    return [{"party": p, "votes": v} for p, v in pairs]


class WinnerMarginAndColour(unittest.TestCase):
    def test_worked_example_winner_margin_and_half_strength_colour(self):
        # 100,000 votes; winner leads by 15,000 = 15% = half of the 30% that gives full colour.
        # Conservative #0087DC blended with white at 62.5%, computed by hand:
        #   R 0.375*255 + 0.625*0   = 95.6  -> 0x60
        #   G 0.375*255 + 0.625*135 = 180.0 -> 0xB4
        #   B 0.375*255 + 0.625*220 = 233.1 -> 0xE9
        result = shade_constituency(cands(
            ("Labour", 25_000), ("Conservative", 40_000),   # winner is not listed first
            ("Liberal Democrat", 20_000), ("Reform UK", 15_000),
        ))

        self.assertEqual(result["status"], "won")
        self.assertEqual(result["winner"], "Conservative")
        self.assertEqual(result["margin_votes"], 15_000)
        self.assertEqual(result["margin_pct"], 15.0)
        self.assertEqual(result["colour"], "#60B4E9")


NO_RESULT_GREY = "#BDBDBD"


class SeatsWithNoClearWinner(unittest.TestCase):
    def test_exact_tie_has_no_winner_and_is_not_decided_by_list_order(self):
        for order in (
            cands(("Labour", 20_000), ("Conservative", 20_000), ("Reform UK", 5_000)),
            cands(("Conservative", 20_000), ("Labour", 20_000), ("Reform UK", 5_000)),
        ):
            result = shade_constituency(order)
            self.assertEqual(result["status"], "tie")
            self.assertIsNone(result["winner"])
            self.assertEqual(result["margin_votes"], 0)
            self.assertEqual(result["colour"], NO_RESULT_GREY)

    def test_empty_missing_or_zero_vote_data_is_no_result_not_a_crash(self):
        for bad in ([], cands(("Labour", 0), ("Conservative", 0))):
            result = shade_constituency(bad)
            self.assertEqual(result["status"], "no_result")
            self.assertIsNone(result["winner"])
            self.assertEqual(result["colour"], NO_RESULT_GREY)

    def test_single_candidate_seat_is_won_with_full_strength_colour(self):
        result = shade_constituency(cands(("Labour", 8_000)))

        self.assertEqual(result["status"], "won")
        self.assertEqual(result["winner"], "Labour")
        self.assertEqual(result["margin_pct"], 100.0)
        self.assertEqual(result["colour"], "#E4003B")   # exactly the party colour


OTHER_COLOUR = "#6D6D6D"

# Exactly as the Commons Library file spells "Main party name" for the 650 winners (checked 2026-11-14).
PARTIES_WON_IN_2024 = [
    "Labour", "Conservative", "Liberal Democrat", "Reform UK", "Green Party",
    "Scottish National Party", "Plaid Cymru", "Sinn Féin",
    "Democratic Unionist Party", "Social Democratic & Labour Party", "Alliance",
    "Traditional Unionist Voice", "Ulster Unionist Party",
]


def full_strength(party):
    return shade_constituency(cands((party, 90_000), ("Nobody", 10_000)))["colour"]


class PartyColours(unittest.TestCase):
    def test_every_party_that_won_in_2024_has_its_own_distinct_colour(self):
        colours = {p: full_strength(p) for p in PARTIES_WON_IN_2024}

        # distinct from each other, and none of them falls back to the neutral colour
        self.assertEqual(len(set(colours.values())), len(PARTIES_WON_IN_2024), colours)
        self.assertNotIn(OTHER_COLOUR, colours.values())
        self.assertNotIn(NO_RESULT_GREY, colours.values())

    def test_independents_the_speaker_and_unknown_parties_get_the_neutral_colour(self):
        for party in ("Independent", "Speaker", "Monster Raving Loony", ""):
            self.assertEqual(full_strength(party), OTHER_COLOUR, party)


class LocalResultColour(unittest.TestCase):
    def test_a_won_ward_gets_its_party_colour_at_full_strength(self):
        from votemap.shading import local_colour

        self.assertEqual(local_colour({"status": "won", "winner": "Labour"}), "#E4003B")
        self.assertEqual(local_colour({"status": "won", "winner": "Conservative"}), "#0087DC")
        self.assertEqual(local_colour({"status": "won", "winner": "Reform UK"}), "#12B6CF")

    def test_a_split_ward_is_the_no_winner_grey_and_independents_and_unknowns_are_neutral(self):
        from votemap.shading import local_colour

        self.assertEqual(local_colour({"status": "split", "winner": None}), NO_RESULT_GREY)
        for party in ("Independent", "Aspire", "Newham Independents Party", ""):
            self.assertEqual(local_colour({"status": "won", "winner": party}), OTHER_COLOUR, party)
        self.assertNotEqual(NO_RESULT_GREY, OTHER_COLOUR)

    def test_a_result_with_no_status_or_no_winner_is_never_painted_as_a_party(self):
        from votemap.shading import local_colour

        for odd in ({}, {"status": "won"}, {"status": "won", "winner": None}, {"status": "weird", "winner": "Labour"}):
            self.assertEqual(local_colour(odd), NO_RESULT_GREY, odd)


if __name__ == "__main__":
    unittest.main()
