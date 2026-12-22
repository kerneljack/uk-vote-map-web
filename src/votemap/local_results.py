from collections import Counter, defaultdict
from dataclasses import dataclass, field

# Democracy Club's party names -> the names used in shading.PARTY_COLOURS.
PARTY_NAMES = {
    "Labour Party": "Labour",
    "Labour and Co-operative Party": "Labour",
    "Conservative and Unionist Party": "Conservative",
    "Liberal Democrats": "Liberal Democrat",
}


def our_party_name(dc_name):
    return PARTY_NAMES.get(dc_name, dc_name)


@dataclass
class WardResults:
    wards: dict = field(default_factory=dict)
    problems: dict = field(default_factory=dict)   # reason -> [ballot ids], never silent


def _votes(ballot_rows):
    """({party: votes}, total) over every candidate, or (None, None) if any count is missing or unreadable:
    a share worked out from some of the votes would be silently wrong."""
    by_party = {}
    for r in ballot_rows:
        count = r["votes_cast"]
        if not (isinstance(count, str) and count.isdigit()):
            return None, None
        party = our_party_name(r["party_name"])
        by_party[party] = by_party.get(party, 0) + int(count)
    return by_party, sum(by_party.values())


def _result_of(ballot_id, date, ballot_rows):
    votes, total = _votes(ballot_rows)
    seats = Counter(our_party_name(r["party_name"]) for r in ballot_rows if r["elected"] == "t")
    top = seats.most_common(2)
    tied = len(top) == 2 and top[0][1] == top[1][1]
    return {
        "status": "split" if tied else "won",
        "winner": None if tied else top[0][0],
        "seats": dict(seats),
        "votes": votes,
        "total": total,
        "ballot": ballot_id,
        "date": date,
    }


def ward_results(rows):
    ballots = defaultdict(list)
    for r in rows:
        ballots[r["ballot_paper_id"]].append(r)

    result = WardResults()
    valid = defaultdict(list)       # gss -> [(date, ballot id, rows)]
    cancelled = defaultdict(list)   # gss -> [ballot id]

    def problem(reason, ballot_id):
        result.problems.setdefault(reason, []).append(ballot_id)

    for ballot_id, ballot_rows in ballots.items():
        first = ballot_rows[0]
        gss = first["gss"]
        if not gss:
            problem("no_gss_code", ballot_id)
        elif first.get("by_election") == "t":
            problem("by_election", ballot_id)   # the map shows the 7 May election only
        elif first["cancelled_poll"] == "t":
            cancelled[gss].append(ballot_id)
        elif not any(r["elected"] == "t" for r in ballot_rows):
            problem("no_winner_recorded", ballot_id)
        else:
            valid[gss].append((first["election_date"], ballot_id, ballot_rows))

    for gss, candidates in valid.items():
        date, ballot_id, ballot_rows = max(candidates, key=lambda c: c[0])
        result.wards[gss] = _result_of(ballot_id, date, ballot_rows)
    for gss, ballot_ids in cancelled.items():
        if gss not in valid:
            for ballot_id in ballot_ids:
                problem("cancelled_poll", ballot_id)
    return result
