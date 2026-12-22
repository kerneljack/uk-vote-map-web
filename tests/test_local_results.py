"""Seam 4: rows of the Democracy Club results CSV -> one result per ward (keyed by gss code).

Rows are what csv.DictReader gives: every value is a string, exactly as in the real file.
Run: PYTHONPATH=src python3 -m unittest discover -s tests -v
"""
import unittest

from votemap.local_results import ward_results


def row(gss="E05007562", party="Labour Party", votes="500", elected="f", seats="1",
        ballot=None, date="2026-05-07", cancelled="f", name="A Person", by_election="f"):
    ballot = ballot or f"local.test.{gss}.{date}"   # real ballot ids are unique per ward
    return {
        "by_election": by_election,
        "ballot_paper_id": ballot, "election_date": date, "gss": gss,
        "party_name": party, "votes_cast": votes, "elected": elected,
        "seats_contested": seats, "cancelled_poll": cancelled, "person_name": name,
    }


class SingleSeatWard(unittest.TestCase):
    def test_elected_candidate_wins_and_party_names_map_to_our_party_names(self):
        rows = [
            row(party="Conservative and Unionist Party", votes="364", elected="f"),
            row(party="Labour and Co-operative Party", votes="410", elected="t"),
            row(party="Liberal Democrats", votes="159", elected="f"),
        ]

        result = ward_results(rows)

        self.assertEqual(result.wards["E05007562"]["status"], "won")
        self.assertEqual(result.wards["E05007562"]["winner"], "Labour")
        self.assertEqual(result.wards["E05007562"]["seats"], {"Labour": 1})


def multi(gss, seats, elected_parties, other_parties=("Reform UK",)):
    """A ward electing `seats` councillors: the elected_parties win, others lose."""
    rows = [row(gss=gss, seats=str(seats), party=p, elected="t", votes="900")
            for p in elected_parties]
    rows += [row(gss=gss, seats=str(seats), party=p, elected="f", votes="300")
             for p in other_parties]
    return rows


class MultiSeatWards(unittest.TestCase):
    def test_majority_of_seats_wins_and_a_clean_sweep_is_a_win(self):
        rows = (
            multi("E05000001", 3, ["Labour Party", "Labour Party", "Green Party"])
            + multi("E05000002", 3, ["Reform UK", "Reform UK", "Reform UK"], ["Labour Party"])
        )

        wards = ward_results(rows).wards

        self.assertEqual(wards["E05000001"]["winner"], "Labour")
        self.assertEqual(wards["E05000001"]["seats"], {"Labour": 2, "Green Party": 1})
        self.assertEqual(wards["E05000001"]["status"], "won")
        self.assertEqual(wards["E05000002"]["winner"], "Reform UK")
        self.assertEqual(wards["E05000002"]["seats"], {"Reform UK": 3})

    def test_an_exact_tie_in_seats_is_split_whatever_the_row_order(self):
        for parties in (["Labour Party", "Green Party"], ["Green Party", "Labour Party"]):
            wards = ward_results(multi("E05000003", 2, parties)).wards
            self.assertEqual(wards["E05000003"]["status"], "split")
            self.assertIsNone(wards["E05000003"]["winner"])
            self.assertEqual(wards["E05000003"]["seats"], {"Labour": 1, "Green Party": 1})

        three_way = multi("E05000004", 3, ["Labour Party", "Green Party", "Reform UK"])
        self.assertEqual(ward_results(three_way).wards["E05000004"]["status"], "split")

    def test_a_two_way_tie_for_most_seats_is_split_even_with_a_third_party_behind(self):
        # 5 seats: Labour 2, Green 2, Reform 1. The two leaders tie; the party on one seat
        # must not turn this into a win.
        rows = multi("E05000005", 5, ["Labour Party", "Labour Party", "Green Party",
                                      "Green Party", "Reform UK"])
        self.assertEqual(ward_results(rows).wards["E05000005"]["status"], "split")


class EveryMajorPartyNameIsMapped(unittest.TestCase):
    def test_each_party_name_in_the_real_file_maps_to_the_name_the_colour_table_uses(self):
        from votemap.shading import PARTY_COLOURS

        real_file_names = {
            "Conservative and Unionist Party": "Conservative",
            "Labour Party": "Labour",
            "Labour and Co-operative Party": "Labour",
            "Liberal Democrats": "Liberal Democrat",
            "Reform UK": "Reform UK",
            "Green Party": "Green Party",
        }
        for i, (dc_name, ours) in enumerate(real_file_names.items()):
            gss = f"E0500{i:04d}"
            winner = ward_results([row(gss=gss, party=dc_name, elected="t")]).wards[gss]["winner"]
            self.assertEqual(winner, ours, dc_name)
            self.assertIn(winner, PARTY_COLOURS, f"{dc_name} would be painted as 'other'")


class TwoValidBallotsForOneWard(unittest.TestCase):
    def test_the_most_recent_valid_regular_ballot_is_the_one_shown(self):
        # A cancelled poll's re-run is not a by-election, so a later date is still the later result.
        earlier = [row(gss="E05000020", date="2026-05-07", party="Labour Party", elected="t")]
        later = [row(gss="E05000020", date="2026-06-25", party="Reform UK", elected="t")]

        for rows in (earlier + later, later + earlier):
            ward = ward_results(rows).wards["E05000020"]
            self.assertEqual(ward["winner"], "Reform UK")
            self.assertEqual(ward["date"], "2026-06-25")


class VoteShares(unittest.TestCase):
    """Per-party votes for each ward, so the page can show a party's share of the vote."""

    def test_votes_are_summed_per_party_across_all_candidates_and_the_total_counts_every_vote_cast(self):
        rows = [row(party="Labour Party", votes="400", elected="t", seats="3", name="A"),
                row(party="Labour and Co-operative Party", votes="350", elected="t", seats="3", name="B"),   # same party for us
                row(party="Labour Party", votes="300", elected="t", seats="3", name="C"),
                row(party="Reform UK", votes="250", elected="f", seats="3", name="D"),
                row(party="Reform UK", votes="150", elected="f", seats="3", name="E")]

        ward = ward_results(rows).wards["E05007562"]

        self.assertEqual(ward["votes"], {"Labour": 1050, "Reform UK": 400})
        self.assertEqual(ward["total"], 1450)

    def test_votes_come_from_the_same_ballot_as_the_winner_when_a_ward_has_two(self):
        earlier = [row(gss="E05000020", date="2026-05-07", party="Labour Party", votes="10", elected="t")]
        later = [row(gss="E05000020", date="2026-06-25", party="Reform UK", votes="77", elected="t")]

        ward = ward_results(earlier + later).wards["E05000020"]

        self.assertEqual((ward["votes"], ward["total"]), ({"Reform UK": 77}, 77))

    def test_a_ballot_with_no_vote_counts_has_no_vote_figures_rather_than_zeros(self):
        rows = [row(party="Labour Party", votes="", elected="t"), row(party="Reform UK", votes="", elected="f")]

        ward = ward_results(rows).wards["E05007562"]

        self.assertEqual(ward["status"], "won")
        self.assertIsNone(ward["votes"])
        self.assertIsNone(ward["total"])

    def test_one_unreadable_count_makes_the_whole_wards_figures_unavailable_not_a_wrong_share(self):
        rows = [row(party="Labour Party", votes="400", elected="t"), row(party="Reform UK", votes="n/a", elected="f")]

        ward = ward_results(rows).wards["E05007562"]

        self.assertIsNone(ward["votes"])
        self.assertIsNone(ward["total"])

    def test_a_party_with_zero_votes_is_listed_with_zero(self):
        rows = [row(party="Labour Party", votes="5", elected="t"), row(party="Reform UK", votes="0", elected="f")]

        ward = ward_results(rows).wards["E05007562"]

        self.assertEqual((ward["votes"], ward["total"]), ({"Labour": 5, "Reform UK": 0}, 5))


class ByElectionsAreExcluded(unittest.TestCase):
    def test_a_by_election_never_replaces_or_adds_to_the_regular_election_result(self):
        regular = [row(gss="E05000030", date="2026-05-07", party="Labour Party", elected="t")]
        by_election = [row(gss="E05000030", date="2026-06-25", party="Reform UK",
                           elected="t", by_election="t", seats="1")]

        for rows in (regular + by_election, by_election + regular):
            result = ward_results(rows)
            self.assertEqual(result.wards["E05000030"]["winner"], "Labour")
            self.assertEqual(result.wards["E05000030"]["date"], "2026-05-07")
            self.assertEqual(result.problems, {"by_election": [by_election[0]["ballot_paper_id"]]})

    def test_a_ward_that_only_had_a_by_election_has_no_result_and_is_reported(self):
        only = [row(gss="E05000031", date="2026-06-18", party="Green Party",
                    elected="t", by_election="t", ballot="local.x.q.by.2026-06-18")]

        result = ward_results(only)

        self.assertNotIn("E05000031", result.wards)
        self.assertEqual(result.problems, {"by_election": ["local.x.q.by.2026-06-18"]})


class CancelledAndRerunPolls(unittest.TestCase):
    def test_a_cancelled_poll_is_replaced_by_its_later_rerun(self):
        cancelled = [row(gss="E05000010", ballot="local.x.w.2026-05-07", date="2026-05-07",
                         cancelled="t", votes="", elected="", party="Labour Party")]
        rerun = [
            row(gss="E05000010", ballot="local.x.w.2026-06-18", date="2026-06-18",
                party="Green Party", votes="700", elected="t"),
            row(gss="E05000010", ballot="local.x.w.2026-06-18", date="2026-06-18",
                party="Labour Party", votes="600", elected="f"),
        ]

        for rows in (cancelled + rerun, rerun + cancelled):   # file order must not matter
            result = ward_results(rows)
            self.assertEqual(result.wards["E05000010"]["winner"], "Green Party")
            self.assertEqual(result.wards["E05000010"]["ballot"], "local.x.w.2026-06-18")
            self.assertEqual(result.problems, {})

    def test_a_cancelled_poll_with_no_rerun_has_no_result_and_is_reported(self):
        rows = [row(gss="E05000011", ballot="local.x.v.2026-05-07", cancelled="t",
                    votes="", elected="")]

        result = ward_results(rows)

        self.assertNotIn("E05000011", result.wards)
        self.assertEqual(result.problems, {"cancelled_poll": ["local.x.v.2026-05-07"]})


class UnusableBallots(unittest.TestCase):
    def test_ballots_without_a_gss_code_or_without_a_recorded_winner_are_reported_by_id(self):
        no_code = [row(gss="", ballot="local.surrey.ash.2026-05-07", elected="t")]
        nobody_elected = [row(gss="E05000012", ballot="local.x.y.2026-05-07",
                              votes="", elected="")]
        fine = [row(gss="E05000013", ballot="local.x.z.2026-05-07", elected="t")]

        result = ward_results(no_code + nobody_elected + fine)

        self.assertEqual(list(result.wards), ["E05000013"])
        self.assertEqual(result.problems, {
            "no_gss_code": ["local.surrey.ash.2026-05-07"],
            "no_winner_recorded": ["local.x.y.2026-05-07"],
        })


if __name__ == "__main__":
    unittest.main()
