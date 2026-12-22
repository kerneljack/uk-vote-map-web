from dataclasses import dataclass, field


@dataclass
class GeneralElectionSeats:
    seats: dict = field(default_factory=dict)      # code -> {"name", "candidates": [{"party", "votes"}]}
    problems: dict = field(default_factory=dict)   # reason -> [codes] (no_code is a count: rows have no id)


def party_label(row):
    """The Speaker and independents have a blank party name and are marked by flag columns only."""
    if row["Candidate is standing as Commons Speaker"] == "true":
        return "Speaker"
    if row["Candidate is standing as independent"] == "true":
        return "Independent"
    return row["Main party name"]


def constituency_candidates(rows):
    result = GeneralElectionSeats()
    seats, spoiled = {}, []
    for row in rows:
        if row["Candidate is notional political party aggregate"] == "true":
            continue   # a party total, not a person
        code = row["Constituency geographic code"].strip()
        if not code:
            result.problems["no_code"] = result.problems.get("no_code", 0) + 1
            continue
        seat = seats.setdefault(code, {"name": row["Constituency name"], "candidates": []})
        votes = row["Candidate vote count"]
        if votes.isdigit():
            seat["candidates"].append({"party": party_label(row), "votes": int(votes)})
        elif code not in spoiled:
            spoiled.append(code)   # one unreadable count makes the whole seat untrustworthy
    result.seats = {code: seat for code, seat in seats.items() if code not in spoiled}
    if spoiled:
        result.problems["bad_votes"] = spoiled
    return result
