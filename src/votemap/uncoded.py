import re
from collections import defaultdict
from dataclasses import dataclass, field


@dataclass
class AssignResult:
    assigned: dict = field(default_factory=dict)   # ballot id -> division code
    problems: dict = field(default_factory=dict)   # reason -> [ballot ids]


def normalise_name(name):
    """'Harlow Parndon & Toddbrook ED' -> 'harlow parndon and toddbrook'."""
    text = name.lower().replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    return re.sub(r"\bed$", "", text).strip()


def county_of(organisation_name):
    return re.sub(r"\s+County Council$", "", organisation_name.strip())


def assign_division_codes(ballots, divisions, taken_codes):
    by_name = defaultdict(list)
    for d in divisions:
        by_name[(d["county"], normalise_name(d["name"]))].append(d["code"])

    result = AssignResult()

    def problem(reason, ballot_id):
        result.problems.setdefault(reason, []).append(ballot_id)

    for b in ballots:
        ballot_id = b["ballot_paper_id"]
        name = normalise_name(b["post_label"])
        codes = by_name.get((county_of(b["organisation_name"]), name), []) if name else []
        if not codes:
            problem("no_match", ballot_id)
        elif len(codes) > 1:
            problem("ambiguous", ballot_id)
        elif codes[0] in taken_codes:
            problem("code_already_used", ballot_id)
        else:
            # Several ballots can map to one division: the same ward polled twice (a cancelled poll
            # and its re-run). Picking between them is ward_results' job once codes are filled in.
            result.assigned[ballot_id] = codes[0]
    return result
