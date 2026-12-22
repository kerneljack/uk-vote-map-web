import math
from dataclasses import dataclass, field

from shapely.geometry import Point, shape
from shapely.strtree import STRtree


@dataclass
class Located:
    assigned: list = field(default_factory=list)            # [(sale, area code)]
    unmatched_by_reason: dict = field(default_factory=dict)  # reason -> number of sales


def _coordinates(sale):
    """(easting, northing) as finite numbers, or None."""
    try:
        e, n = sale["easting"], sale["northing"]
    except KeyError:
        return None
    for v in (e, n):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            return None
    return e, n


def assign_by_location(sales, areas):
    shapes = [shape(a["geometry"]) for a in areas]
    tree = STRtree(shapes)
    result = Located()

    def miss(reason):
        result.unmatched_by_reason[reason] = result.unmatched_by_reason.get(reason, 0) + 1

    for s in sales:
        xy = _coordinates(s)
        if xy is None:
            miss("no_coordinates")
            continue
        # "intersects" so a point on an area's own edge is inside it; on a shared edge it hits both.
        hits = tree.query(Point(*xy), predicate="intersects")
        if len(hits) == 1:
            result.assigned.append((s, areas[hits[0]]["code"]))
        else:
            miss("outside_all_areas" if len(hits) == 0 else "several_areas")
    return result
