import re
from collections import Counter
from dataclasses import dataclass, field


@dataclass
class JoinResult:
    assigned: list = field(default_factory=list)
    unmatched: list = field(default_factory=list)
    unmatched_by_reason: dict = field(default_factory=dict)


def normalise_postcode(raw):
    """'sw1a1aa' -> 'SW1A 1AA'; None if it cannot be a UK postcode (5-7 chars)."""
    if not isinstance(raw, str):
        return None
    compact = "".join(raw.split()).upper()
    if not 5 <= len(compact) <= 7:
        return None
    return f"{compact[:-3]} {compact[-3:]}"


def is_northern_ireland(normalised):
    """BT postcodes: their data has a separate, restrictive licence, so we never use it."""
    return re.match(r"BT\d", normalised) is not None


def join_sales_to_areas(sales, lookup):
    index = {}
    for pc, area in lookup.items():
        key = normalise_postcode(pc)
        if key:
            index[key] = area
    result = JoinResult()
    reasons = Counter()
    for s in sales:
        key = normalise_postcode(s["postcode"])
        if key is None:
            reason = "invalid_postcode"
        elif is_northern_ireland(key):
            reason = "northern_ireland"
        elif key not in index:
            reason = "not_in_lookup"
        elif index[key] is None:
            reason = "no_area"
        else:
            result.assigned.append((s, index[key]))
            continue
        result.unmatched.append(s)
        reasons[reason] += 1
    result.unmatched_by_reason = dict(reasons)
    return result
