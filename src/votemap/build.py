from dataclasses import dataclass, field
from datetime import date

from votemap.attach import attach_layers
from votemap.division_counties import divisions_with_county
from votemap.ge_rows import constituency_candidates
from votemap.join import is_northern_ireland, join_sales_to_areas, normalise_postcode
from votemap.local_results import ward_results
from votemap.locate import assign_by_location
from votemap.prices import median_price_by_area, window_start
from votemap.reproject import reproject_geometry
from votemap.shading import PARTY_COLOURS, local_colour, shade_constituency
from votemap.uncoded import assign_division_codes

COORDINATE_PLACES = 5   # about 1 metre: plenty for a web map, and keeps the files small


@dataclass
class Limits:
    max_neutral_share: float = 0.03           # winners with no party colour (real 2024: 6 of 632 = 0.9%)
    max_unmatched_sales_share: float = 0.01   # sales with no area (real: about 0.04%)
    max_data_age_days: int = 62               # as_of may not be this much later than the newest sale
    min_division_located_share: float = 0.95     # of sales whose postcode has a division code, the share placed in one (real: 99.996%)
    min_priced_constituency_share: float = 0.5   # constituencies with a median (real: 575 of 632: Scotland has none)


class BuildError(Exception):
    """The build would write a map that is silently wrong; the message lists every reason."""

    def __init__(self, message, report=None):
        super().__init__(message)
        self.report = report or {}


@dataclass
class Built:
    datasets: dict = field(default_factory=dict)
    report: dict = field(default_factory=dict)


def _rounded(geometry):
    def walk(c):
        return [round(c[0], COORDINATE_PLACES), round(c[1], COORDINATE_PLACES)] \
            if c and isinstance(c[0], float) else [walk(part) for part in c]
    return {"type": geometry["type"], "coordinates": walk(geometry["coordinates"])}


def _collection(attached):
    features = [{
        "type": "Feature",
        "properties": f["properties"],
        "geometry": _rounded(reproject_geometry(f["geometry"])),
    } for f in attached.features]
    return {"type": "FeatureCollection", "features": features}


def _price_by_code(sales, postcodes, area_key, as_of):
    lookup = {pc: rec[area_key] for pc, rec in postcodes.items()}
    joined = join_sales_to_areas(sales, lookup)
    return median_price_by_area(joined.assigned, as_of=as_of), joined


def _price_by_location(sales, postcodes, area_features, code_property, as_of):
    """(prices, stats). Placing a sale is only meaningful for British National Grid coordinates, so Northern Ireland (BT)
    postcodes, whose NSPL grid references are IRISH grid, are never given coordinates here."""
    located, with_code = [], 0
    for s in sales:
        key = normalise_postcode(s["postcode"])
        record = postcodes.get(key)
        usable = record is not None and not (key and is_northern_ireland(key))
        has_code = record is not None and record["division"] is not None
        with_code += has_code
        located.append({**s, "easting": record["easting"] if usable else None,
                        "northing": record["northing"] if usable else None, "_has_division_code": has_code})
    areas = [{"code": f["properties"][code_property], "geometry": f["geometry"]} for f in area_features]
    result = assign_by_location(located, areas)
    stats = {"with_division_code": with_code,
             "located": sum(1 for s, _ in result.assigned if s["_has_division_code"]),
             "unmatched_by_reason": result.unmatched_by_reason}
    return median_price_by_area(result.assigned, as_of=as_of), stats


def _general_election_layer(rows):
    layer = {}
    for code, seat in constituency_candidates(rows).seats.items():
        shaded = shade_constituency(seat["candidates"])
        votes = {}
        for candidate in seat["candidates"]:
            votes[candidate["party"]] = votes.get(candidate["party"], 0) + candidate["votes"]
        layer[code] = {"status": shaded["status"], "winner": shaded["winner"], "colour": shaded["colour"],
                       "margin_votes": shaded["margin_votes"], "margin_pct": round(shaded["margin_pct"], 1),
                       "votes": votes, "total": sum(votes.values())}
    return layer


def _locate_divisions(division_features, county_features):
    """Which county each division's centroid falls in (computed once, used for ballots and for the county hint)."""
    divisions = [{"code": f["properties"]["CED26CD"], "name": f["properties"]["CED26NM"],
                  "easting": f["properties"]["BNG_E"], "northing": f["properties"]["BNG_N"]}
                 for f in division_features]
    counties = [{"name": f["properties"]["CTYUA25NM"], "geometry": f["geometry"]} for f in county_features]
    return divisions_with_county(divisions, counties)


def _with_recovered_codes(rows, located):
    """(rows with recovered codes, number of ballots recovered).

    Gives ballots with no gss code a county-division code, matched by name within their county."""
    first_pass = ward_results(rows)
    uncoded_ids = set(first_pass.problems.get("no_gss_code", []))
    if not uncoded_ids:
        return rows, 0
    ballots = {}
    for r in rows:
        if r["ballot_paper_id"] in uncoded_ids:
            ballots.setdefault(r["ballot_paper_id"], r)
    assigned = assign_division_codes(list(ballots.values()), located.divisions,
                                     taken_codes=set(first_pass.wards))
    recovered = [{**r, "gss": assigned.assigned.get(r["ballot_paper_id"], r["gss"])} for r in rows]
    return recovered, len(assigned.assigned)


def _local_election_layers(rows, located):
    """(ward layer, division layer, local report)."""
    recovered_rows, recovered = _with_recovered_codes(rows, located)
    results = ward_results(recovered_rows)
    layer = {code: {"status": w["status"], "winner": w["winner"], "colour": local_colour(w), "seats": w["seats"],
                       "votes": w["votes"], "total": w["total"]}
             for code, w in results.wards.items()}
    divisions = {c: v for c, v in layer.items() if c.startswith("E58")}
    wards = {c: v for c, v in layer.items() if not c.startswith("E58")}
    report = {
        "recovered_ballots": recovered,
        "no_code_left": results.problems.get("no_gss_code", []),
        "excluded_by_elections": results.problems.get("by_election", []),
        "other_problems": {k: v for k, v in results.problems.items() if k not in ("no_gss_code", "by_election")},
    }
    return wards, divisions, report


def _county_outlines(county_features):
    """(attached, collection): the counties and unitary authorities as bare outlines (a code and a name), which the page draws
    behind the county divisions so the parts of the UK with no county council are not left blank."""
    attached = attach_layers(county_features, {}, code_property="CTYUA25CD", name_property="CTYUA25NM")
    features = [{
        "type": "Feature",
        "properties": {"code": f["properties"]["code"], "name": f["properties"]["name"]},
        "geometry": _rounded(reproject_geometry(f["geometry"])),
    } for f in attached.features]
    return attached, {"type": "FeatureCollection", "features": features}


def _dataset_report(collection):
    features = collection["features"]
    prices = [f["properties"]["price"] for f in features if f["properties"]["price"] is not None]
    return {
        "shapes": len(features),
        "with_election": sum(1 for f in features if f["properties"]["election"] is not None),
        "priced": sum(1 for p in prices if p["median"] is not None),
        "under_10_sales": sum(1 for p in prices if p["median"] is None),
    }


# Longitude/latitude box around the UK. The real data spans lon -8.650..1.764 and lat 49.865..60.861, so this is a few
# kilometres of slack. The south edge matters: grid-metre values mistaken for degrees collapse to lat 49.767, just below it.
UK_BOX = (-8.9, 2.0, 49.8, 61.0)     # west, east, south, north


def _outside_uk(collection):
    """Codes of shapes with any vertex outside the UK box (a wrong coordinate system, not a real place)."""
    west, east, south, north = UK_BOX

    def vertices(coordinates):
        if coordinates and isinstance(coordinates[0], (int, float)):      # a position: whole numbers count too
            yield coordinates
        else:
            for part in coordinates:
                yield from vertices(part)

    return [f["properties"]["code"] for f in collection["features"]
            if any(not (west <= lon <= east and south <= lat <= north)
                   for lon, lat in vertices(f["geometry"]["coordinates"]))]


def _outside_uk_failures(name, collection):
    outside = _outside_uk(collection)
    if not outside:
        return []
    return [f"{name}: {len(outside)} shapes are outside the UK (wrong coordinate system?): {outside[:10]}"]


def _data_loss_failures(name, attached):
    """Things that mean the finished map would be silently wrong."""
    failures = []
    orphans = attached.data_without_shape.get("election")
    if orphans:
        failures.append(f"{name}: election results with no shape on the map: {sorted(orphans)}")
    for reason, items in attached.problems.items():
        failures.append(f"{name}: {reason}: {items}")
    return failures


def _currency_failures(sales, as_of, limits, today):
    if not sales:
        return ["there are no sales at all"]
    failures = []
    newest = max(s["date"] for s in sales)
    earliest = min(s["date"] for s in sales)
    if newest > today:
        failures.append(f"the newest sale ({newest}) is in the future (today is {today}): a mistyped date would "
                        "move as_of to the wrong month")
    if newest > as_of:
        failures.append(f"as_of {as_of} is before the newest sale ({newest}): recent sales would be silently ignored")
    elif (as_of - newest).days > limits.max_data_age_days:
        failures.append(f"as_of {as_of} is {(as_of - newest).days} days after the newest sale ({newest}): "
                        "use the last day of the data's own month, not today's date")
    start = window_start(as_of)
    if earliest > start:
        failures.append(f"the data does not cover the whole 12-month window: it starts {start} but the earliest "
                        f"sale is {earliest} (is an older Price Paid file missing?)")
    return failures


def _neutral_failures(general_election, limits):
    neutral = [seat["winner"] for seat in general_election.values()
               if seat["status"] == "won" and seat["winner"] not in PARTY_COLOURS]
    if general_election and len(neutral) / len(general_election) > limits.max_neutral_share:
        names = sorted({str(n) for n in neutral})
        return [f"{len(neutral)} of {len(general_election)} general-election winners get the neutral colour "
                f"(limit {limits.max_neutral_share:.0%}); party names with no colour: {names}"]
    return []


def _is_northern_ireland(code):
    """GSS codes begin with a letter for the country: E England, W Wales, S Scotland, N Northern Ireland (N05 constituencies, N08
    wards, N09 districts). The map covers Great Britain only: Northern Ireland has no house prices here, its postcodes are never
    used, and ONS excludes 'Northern Ireland data' from its free re-use permission."""
    return str(code or "").strip().startswith("N")


def _without_northern_ireland(features, code_property):
    kept = [f for f in features if not _is_northern_ireland(f.get("properties", {}).get(code_property))]
    return kept, len(features) - len(kept)


def build_datasets(*, as_of, sales, postcodes, constituency_rows=(), constituency_features=(),
                   local_rows=(), ward_features=(), division_features=(), county_features=(), limits=None,
                   today=None):
    limits = limits or Limits()
    today = today or date.today()
    built, failures = Built(), []
    # Great Britain only: leave Northern Ireland out of every input before anything is built, and say how much was left out.
    constituency_rows = list(constituency_rows)
    ni_seats = {row["Constituency geographic code"] for row in constituency_rows
                if _is_northern_ireland(row["Constituency geographic code"])}
    constituency_rows = [r for r in constituency_rows if not _is_northern_ireland(r["Constituency geographic code"])]
    local_rows = list(local_rows)
    ni_local_rows = [r for r in local_rows if _is_northern_ireland(r.get("gss"))]
    local_rows = [r for r in local_rows if not _is_northern_ireland(r.get("gss"))]
    constituency_features, ni_constituencies = _without_northern_ireland(list(constituency_features), "PCON24CD")
    ward_features, ni_wards = _without_northern_ireland(list(ward_features), "WD26CD")
    division_features, ni_divisions = _without_northern_ireland(list(division_features), "CED26CD")
    county_features, ni_counties = _without_northern_ireland(list(county_features), "CTYUA25CD")
    left_out = {"constituency_shapes": ni_constituencies, "election_seats": len(ni_seats), "wards": ni_wards,
                "divisions": ni_divisions, "counties": ni_counties, "local_result_rows": len(ni_local_rows)}
    failures += _currency_failures(sales, as_of, limits, today)

    general_election = _general_election_layer(constituency_rows)
    if not general_election:
        failures.append("no general-election results could be read from the input")
    failures += _neutral_failures(general_election, limits)
    constituency_price, joined = _price_by_code(sales, postcodes, "constituency", as_of)
    attached = attach_layers(
        constituency_features,
        {"election": general_election, "price": constituency_price},
        code_property="PCON24CD", name_property="PCON24NM")
    built.datasets["constituencies"] = _collection(attached)
    failures += _outside_uk_failures("constituencies", built.datasets["constituencies"])
    failures += _data_loss_failures("constituencies", attached)
    constituencies = _dataset_report(built.datasets["constituencies"])
    if constituencies["shapes"] and constituencies["priced"] / constituencies["shapes"] < limits.min_priced_constituency_share:
        failures.append(f"constituencies: only {constituencies['priced']} of {constituencies['shapes']} are priced "
                        f"(limit {limits.min_priced_constituency_share:.0%}): is the sales data wrong or incomplete?")
    missing = attached.shapes_without_data.get("election")
    if missing:    # a general election has a result for every constituency
        failures.append(f"constituencies: no election result for {sorted(missing)}")
    if sales and len(joined.unmatched) / len(sales) > limits.max_unmatched_sales_share:
        failures.append(f"sales: {len(joined.unmatched)} of {len(sales)} have no constituency "
                        f"{joined.unmatched_by_reason} (limit {limits.max_unmatched_sales_share:.0%})")

    located = _locate_divisions(division_features, county_features)
    ward_election, division_election, local_report = _local_election_layers(local_rows, located)
    ward_price, _ = _price_by_code(sales, postcodes, "ward", as_of)
    attached = attach_layers(
        ward_features,
        {"election": ward_election, "price": ward_price},
        code_property="WD26CD", name_property="WD26NM", context_property="LAD26NM")
    built.datasets["wards"] = _collection(attached)
    failures += _outside_uk_failures("wards", built.datasets["wards"])
    failures += _data_loss_failures("wards", attached)

    county_of = {d["code"]: d["county"] for d in located.divisions}
    divisions_with_county_hint = [
        {**f, "properties": {**f["properties"], "COUNTY": county_of.get(f["properties"]["CED26CD"])}}
        for f in division_features]
    division_price, division_stats = _price_by_location(sales, postcodes, division_features, "CED26CD", as_of)
    attached = attach_layers(
        divisions_with_county_hint,
        {"election": division_election, "price": division_price},
        code_property="CED26CD", name_property="CED26NM", context_property="COUNTY")
    built.datasets["divisions"] = _collection(attached)
    if division_stats["with_division_code"] and \
            division_stats["located"] / division_stats["with_division_code"] < limits.min_division_located_share:
        failures.append(f"divisions: only {division_stats['located']} of {division_stats['with_division_code']} sales with a "
                        f"division code could be placed in a division (limit {limits.min_division_located_share:.0%}): "
                        f"{division_stats['unmatched_by_reason']}")
    failures += _outside_uk_failures("divisions", built.datasets["divisions"])
    failures += _data_loss_failures("divisions", attached)

    county_attached, built.datasets["counties"] = _county_outlines(county_features)
    failures += _outside_uk_failures("counties", built.datasets["counties"])
    failures += _data_loss_failures("counties", county_attached)

    neutral = {}
    for seat in general_election.values():
        if seat["status"] == "won" and seat["winner"] not in PARTY_COLOURS:
            neutral[seat["winner"]] = neutral.get(seat["winner"], 0) + 1
    built.report = {
        "sales": {"total": len(sales), "without_constituency": joined.unmatched_by_reason,
                  "division_location": division_stats},
        "general_election": {"seats": len(general_election), "neutral_winners": neutral},
        "local": local_report,
        "datasets": {name: _dataset_report(collection) for name, collection in built.datasets.items() if name != "counties"},
        "counties": {"shapes": len(built.datasets["counties"]["features"])},
        "northern_ireland_left_out": left_out,
    }
    if failures:
        raise BuildError("the build would write a wrong map:\n- " + "\n- ".join(failures), built.report)
    return built
