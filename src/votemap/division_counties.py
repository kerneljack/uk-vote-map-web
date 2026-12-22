from dataclasses import dataclass, field

from shapely.geometry import Point, shape


@dataclass
class DivisionCounties:
    divisions: list = field(default_factory=list)   # copies of the input, each with a "county"
    problems: dict = field(default_factory=dict)    # reason -> [division codes]


def divisions_with_county(divisions, counties):
    shapes = [(c["name"], shape(c["geometry"])) for c in counties]
    result = DivisionCounties()
    for d in divisions:
        point = Point(d["easting"], d["northing"])
        names = [name for name, geometry in shapes if geometry.contains(point)]
        if len(names) == 1:
            result.divisions.append({**d, "county": names[0]})
        else:
            reason = "no_county" if not names else "several_counties"
            result.problems.setdefault(reason, []).append(d["code"])
    return result
