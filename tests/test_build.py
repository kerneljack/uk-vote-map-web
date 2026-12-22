"""Seam 10: loaded data in -> finished map datasets + a report out (no file or network access).

A tiny invented world near Aldershot: grid coordinates are real British National Grid metres, so the
reprojected output must land near lon -0.8, lat 51.3. Expected colours are worked out by hand in the comments.
Run: PYTHONPATH=src python3 -m pytest -q tests
"""
import unittest
from datetime import date

from votemap.build import BuildError, Limits, build_datasets

AS_OF = date(2026, 9, 30)


def box(e, n, size):
    return [[e, n], [e + size, n], [e + size, n + size], [e, n + size], [e, n]]


def poly(*rings):
    return {"type": "Polygon", "coordinates": list(rings)}


def pcon_feature(code, name, e, n):
    return {"type": "Feature", "geometry": poly(box(e, n, 2000)),
            "properties": {"PCON24CD": code, "PCON24NM": name, "BNG_E": e + 1000, "BNG_N": n + 1000}}


def ge_row(code, name, party, votes):
    return {
        "Constituency geographic code": code, "Constituency name": name, "Main party name": party,
        "Adjunct party name": "", "Candidate vote count": str(votes),
        "Candidate is standing as Commons Speaker": "false",
        "Candidate is standing as independent": "false",
        "Candidate is notional political party aggregate": "false",
    }


def sale(postcode, price, when=date(2026, 3, 1)):
    return {"postcode": postcode, "price": price, "date": when, "type": "T"}


def record(postcode, **codes):
    base = {"postcode": postcode, "ward": None, "constituency": None, "division": None,
            "easting": None, "northing": None, "live": True}
    base.update(codes)
    return base


def small_world():
    constituencies = [pcon_feature("E14000001", "Alderton", 484000, 155000),
                      pcon_feature("E14000002", "Bexford", 487000, 155000)]
    ge_rows = [
        ge_row("E14000001", "Alderton", "Labour", 600), ge_row("E14000001", "Alderton", "Conservative", 400),
        ge_row("E14000002", "Bexford", "Conservative", 700), ge_row("E14000002", "Bexford", "Labour", 300),
    ]
    postcodes, sales = {}, []
    for i in range(12):        # 12 sales in Alderton: enough for a median
        pc = f"AA1 {i}AA"
        postcodes[pc] = record(pc, constituency="E14000001")
        # 100k..210k: median (150k+160k)/2 = 155k. The first sale is on the window's first day, as real data covers it.
        sales.append(sale(pc, 100_000 + i * 10_000, when=date(2025, 10, 1) if i == 0 else date(2026, 3, 1)))
    for i in range(3):         # only 3 in Bexford: under the 10-sale cutoff
        pc = f"BB2 {i}BB"
        postcodes[pc] = record(pc, constituency="E14000002")
        sales.append(sale(pc, 300_000, when=date(2026, 9, 20)))      # the newest data: keeps as_of honest
    return dict(as_of=AS_OF, sales=sales, postcodes=postcodes, constituency_rows=ge_rows,
                constituency_features=constituencies)


def northern_ireland_world():
    """The Great Britain test world plus Northern Ireland entries in every input (GSS codes begin with the country's letter:
    N05 constituencies, N08 wards, N09 districts), and a Scottish constituency to prove only the N prefix is left out."""
    world = local_world()
    world["constituency_features"] = world["constituency_features"] + [
        pcon_feature("N05000001", "Belfast East", 480000, 150000), pcon_feature("S14000001", "Glenmore", 300000, 700000)]
    world["constituency_rows"] = world["constituency_rows"] + [
        ge_row("N05000001", "Belfast East", "Alliance", 400), ge_row("N05000001", "Belfast East", "Democratic Unionist Party", 500),
        ge_row("S14000001", "Glenmore", "Scottish National Party", 900), ge_row("S14000001", "Glenmore", "Labour", 100)]
    world["ward_features"] = world["ward_features"] + [ward_feature("N08000001", "Ards", 481000, 151000)]
    world["county_features"] = world["county_features"] + [
        {"type": "Feature", "properties": {"CTYUA25CD": "N09000001", "CTYUA25NM": "Antrim"}, "geometry": poly(box(482000, 152000, 3000))}]
    world["local_rows"] = world["local_rows"] + [dc("N08000001", "Sinn Féin", "t", label="Ards")]
    return world


class NorthernIrelandIsLeftOut(unittest.TestCase):
    """The map covers Great Britain only. Northern Ireland's shapes and the results for them are dropped before anything is built,
    so nothing of it reaches the data files, and results with no shape are not reported as data loss."""

    def test_no_northern_ireland_shape_reaches_any_dataset(self):
        built = build_datasets(**northern_ireland_world())

        for name, collection in built.datasets.items():
            codes = [f["properties"]["code"] for f in collection["features"]]
            self.assertFalse([c for c in codes if c.startswith("N")], f"{name}: {codes}")

    def test_scotland_and_wales_are_untouched_only_the_n_prefix_is_left_out(self):
        built = build_datasets(**northern_ireland_world())

        constituencies = {f["properties"]["code"]: f["properties"] for f in built.datasets["constituencies"]["features"]}
        self.assertEqual(sorted(constituencies), ["E14000001", "E14000002", "S14000001"])
        self.assertEqual(constituencies["S14000001"]["election"]["winner"], "Scottish National Party")
        self.assertIn("S13000001", [f["properties"]["code"] for f in built.datasets["wards"]["features"]])

    def test_northern_ireland_results_with_no_shape_are_not_data_loss(self):
        world = small_world()
        world["constituency_rows"] = world["constituency_rows"] + [ge_row("N05000002", "Belfast North", "Sinn Féin", 700)]

        built = build_datasets(**world)     # without the filter: "election results with no shape on the map: ['N05000002']"

        self.assertEqual(built.report["general_election"]["seats"], 2)

    def test_the_report_says_what_was_left_out_so_a_human_can_see_the_filter_worked(self):
        built = build_datasets(**northern_ireland_world())

        self.assertEqual(built.report["northern_ireland_left_out"],
                         {"constituency_shapes": 1, "election_seats": 1, "wards": 1, "divisions": 0, "counties": 1,
                          "local_result_rows": 1})

    def test_the_report_says_nothing_was_left_out_when_the_input_has_no_northern_ireland(self):
        built = build_datasets(**local_world())

        self.assertEqual(built.report["northern_ireland_left_out"],
                         {"constituency_shapes": 0, "election_seats": 0, "wards": 0, "divisions": 0, "counties": 0,
                          "local_result_rows": 0})


class ConstituencyDataset(unittest.TestCase):
    def test_each_constituency_carries_its_colour_margin_and_price_and_comes_out_as_lon_lat(self):
        built = build_datasets(**small_world())

        features = built.datasets["constituencies"]["features"]
        by_code = {f["properties"]["code"]: f for f in features}
        a, b = by_code["E14000001"]["properties"], by_code["E14000002"]["properties"]

        self.assertEqual(built.datasets["constituencies"]["type"], "FeatureCollection")
        # A: Labour 600 v 400: margin 20% -> strength 0.75 -> #EB406C.  B: Conservative by 40% -> full #0087DC.
        self.assertEqual(a["election"], {"status": "won", "winner": "Labour", "colour": "#EB406C",
                                         "margin_votes": 200, "margin_pct": 20.0,
                                         "votes": {"Labour": 600, "Conservative": 400}, "total": 1000})
        self.assertEqual(b["election"]["colour"], "#0087DC")
        self.assertEqual(a["price"], {"median": 155_000, "count": 12})
        self.assertEqual(b["price"], {"median": None, "count": 3})     # under 10 sales: count only
        self.assertEqual((a["name"], b["name"]), ("Alderton", "Bexford"))
        self.assertEqual(set(a), {"code", "name", "context", "election", "price"})   # nothing else leaks through
        self.assertIsNone(a["context"])                                  # constituency names need no hint
        ring = by_code["E14000001"]["geometry"]["coordinates"][0]
        for lon, lat in ring:
            self.assertTrue(-0.9 < lon < -0.6 and 51.2 < lat < 51.4, (lon, lat))
            self.assertEqual(lon, round(lon, 5))
            self.assertEqual(lat, round(lat, 5))


def dc(gss, party, elected, seats="1", org="Test Council", label="Somewhere", votes="500", ballot=None):
    return {"ballot_paper_id": ballot or f"local.test.{gss or label}.2026-05-07", "election_date": "2026-05-07",
            "gss": gss, "party_name": party, "votes_cast": votes, "elected": elected,
            "seats_contested": seats, "cancelled_poll": "f", "by_election": "f", "person_name": "X",
            "organisation_name": org, "post_label": label}


def ward_feature(code, name, e, n):
    return {"type": "Feature", "geometry": poly(box(e, n, 2000)),
            "properties": {"WD26CD": code, "WD26NM": name, "LAD26NM": "Somewhere", "BNG_E": e, "BNG_N": n}}


def division_feature(code, name, e, n):
    return {"type": "Feature", "geometry": poly(box(e, n, 2000)),
            "properties": {"CED26CD": code, "CED26NM": name, "BNG_E": e + 1000, "BNG_N": n + 1000}}


def local_world():
    world = small_world()
    wards = [ward_feature("E05000001", "Abbey", 484000, 155000), ward_feature("E05000002", "Bridge", 487000, 155000),
             ward_feature("S13000001", "Glen", 300000, 700000)]
    divisions = [division_feature("E58000001", "Norfolk Division ED", 490000, 155000)]
    counties = [{"type": "Feature", "properties": {"CTYUA25CD": "E10000020", "CTYUA25NM": "Norfolk"},
                 "geometry": poly(box(489000, 154000, 5000))}]
    rows = [
        dc("E05000001", "Labour Party", "t", label="Abbey"), dc("E05000001", "Reform UK", "f", label="Abbey"),
        dc("E05000002", "Green Party", "t", seats="2", label="Bridge"),
        dc("E05000002", "Reform UK", "t", seats="2", label="Bridge"),            # 1-1: split
        dc("", "Reform UK", "t", org="Norfolk County Council", label="Norfolk Division"),   # uncoded
        dc("", "Labour Party", "f", org="Norfolk County Council", label="Norfolk Division"),
    ]
    for i in range(11):      # 11 sales in Abbey (code join)
        pc = f"CC3 {i}CC"
        world["postcodes"][pc] = record(pc, ward="E05000001", constituency="E14000001")
        world["sales"].append(sale(pc, 200_000))
    for i in range(2):       # 2 sales in Bridge (under the cutoff)
        pc = f"DD4 {i}DD"
        world["postcodes"][pc] = record(pc, ward="E05000002", constituency="E14000002")
        world["sales"].append(sale(pc, 250_000))
    for i in range(10):      # 10 sales located inside the Norfolk division (by coordinates only)
        pc = f"EE5 {i}EE"
        world["postcodes"][pc] = record(pc, easting=491000 + i, northing=156000, division="E58099999",
                                        constituency="E14000002")
        world["sales"].append(sale(pc, 300_000 + i * 1000))
    world.update(local_rows=rows, ward_features=wards, division_features=divisions, county_features=counties)
    return world


class CountyOutlines(unittest.TestCase):
    """The counties and unitary authorities, kept only as outlines for the page to draw behind the county divisions
    (the divisions cover just the English counties with a county council: the rest of the UK would be blank)."""

    def test_each_county_comes_out_as_a_plain_outline_with_only_a_code_and_a_name(self):
        built = build_datasets(**local_world())

        counties = built.datasets["counties"]
        self.assertEqual(counties["type"], "FeatureCollection")
        self.assertEqual(len(counties["features"]), 1)
        feature = counties["features"][0]
        self.assertEqual(feature["properties"], {"code": "E10000020", "name": "Norfolk"})    # nothing else: the file stays small
        self.assertEqual(feature["geometry"]["type"], "Polygon")
        for lon, lat in feature["geometry"]["coordinates"][0]:
            self.assertTrue(-9 < lon < 2 and 49.8 < lat < 61, (lon, lat))                  # reprojected to longitude/latitude
            self.assertEqual((lon, lat), (round(lon, 5), round(lat, 5)))

    def test_the_outlines_are_present_and_empty_when_no_counties_are_given(self):
        built = build_datasets(**small_world())

        self.assertEqual(built.datasets["counties"], {"type": "FeatureCollection", "features": []})

    def test_a_county_code_used_twice_or_missing_stops_the_build_and_says_so(self):
        world = local_world()
        twin = dict(world["county_features"][0])
        world["county_features"] = world["county_features"] + [twin]
        with self.assertRaises(BuildError) as caught:
            build_datasets(**world)
        self.assertIn("counties", str(caught.exception))
        self.assertIn("duplicate_shape_code", str(caught.exception))

        world = local_world()
        world["county_features"] = [{**world["county_features"][0], "properties": {"CTYUA25NM": "Nowhere"}}]
        with self.assertRaises(BuildError) as caught:
            build_datasets(**world)
        self.assertIn("counties", str(caught.exception))
        self.assertIn("no_code", str(caught.exception))

    def test_a_county_outside_the_uk_means_the_wrong_coordinate_system_and_stops_the_build(self):
        world = local_world()
        world["county_features"] = [{**world["county_features"][0], "geometry": poly(box(48_900_000, 15_400_000, 5000))}]

        with self.assertRaises(BuildError) as caught:
            build_datasets(**world)

        self.assertIn("counties", str(caught.exception))
        self.assertIn("outside the UK", str(caught.exception))

    def test_the_report_counts_the_outlines_without_pretending_they_have_prices_or_results(self):
        built = build_datasets(**local_world())

        self.assertEqual(built.report["counties"], {"shapes": 1})
        self.assertNotIn("counties", built.report["datasets"])


class TheReport(unittest.TestCase):
    def test_the_report_says_what_was_matched_dropped_and_left_unpriced(self):
        world = local_world()
        world["sales"].append(sale("ZZ9 9ZZ", 100_000))                           # 1 sale with no area
        world["local_rows"] += [dict(dc("E05000001", "Reform UK", "t", ballot="local.bye.2026-06-25"),
                                     by_election="t", election_date="2026-06-25")]   # a by-election: excluded
        world["local_rows"] += [dc("", "Labour Party", "t", label="Unknowable", org="Norfolk County Council")]

        world["local_rows"] += [dict(dc("E05000003", "Labour Party", "", ballot="local.cancelled.2026-05-07"),
                                     cancelled_poll="t", votes_cast="")]                   # cancelled, no re-run

        built = build_datasets(**world, limits=Limits(max_unmatched_sales_share=0.5))
        report = built.report

        self.assertEqual(report["local"]["other_problems"], {"cancelled_poll": ["local.cancelled.2026-05-07"]})
        self.assertEqual(report["sales"]["total"], len(world["sales"]))
        self.assertEqual(report["sales"]["without_constituency"], {"not_in_lookup": 1})
        self.assertEqual(report["general_election"]["seats"], 2)
        self.assertEqual(report["general_election"]["neutral_winners"], {})
        self.assertEqual(report["local"]["excluded_by_elections"], ["local.bye.2026-06-25"])
        self.assertEqual(report["local"]["no_code_left"], ["local.test.Unknowable.2026-05-07"])
        self.assertEqual(report["local"]["recovered_ballots"], 1)
        # Alderton: 12 + 11 sales; Bexford: 3 + 2 + 10 sales. Both reach the 10-sale cutoff.
        self.assertEqual(report["datasets"]["constituencies"],
                         {"shapes": 2, "with_election": 2, "priced": 2, "under_10_sales": 0})
        self.assertEqual(report["datasets"]["wards"],
                         {"shapes": 3, "with_election": 2, "priced": 1, "under_10_sales": 1})
        self.assertEqual(report["datasets"]["divisions"],
                         {"shapes": 1, "with_election": 1, "priced": 1, "under_10_sales": 0})


class ReportWhenNothingNeedsRecovering(unittest.TestCase):
    def test_a_build_with_no_uncoded_ballots_reports_zero_recovered_and_no_problems(self):
        built = build_datasets(**small_world())

        self.assertEqual(built.report["local"], {"recovered_ballots": 0, "no_code_left": [],
                                                 "excluded_by_elections": [], "other_problems": {}})


class FailLoudlyOnDataLoss(unittest.TestCase):
    def test_election_results_that_match_no_shape_stop_the_build_and_name_the_codes(self):
        world = small_world()
        world["constituency_rows"] += [ge_row("E14999999", "Nowhere", "Labour", 500),
                                       ge_row("E14999999", "Nowhere", "Conservative", 100)]

        with self.assertRaises(BuildError) as caught:
            build_datasets(**world)

        self.assertIn("E14999999", str(caught.exception))
        self.assertIn("constituencies", str(caught.exception))

    def test_local_results_that_match_no_ward_or_division_stop_the_build(self):
        world = local_world()
        world["local_rows"] += [dc("E05999999", "Labour Party", "t", label="Ghost Ward")]

        with self.assertRaises(BuildError) as caught:
            build_datasets(**world)

        self.assertIn("E05999999", str(caught.exception))

    def test_a_county_division_result_with_no_division_shape_stops_the_build(self):
        world = local_world()
        world["local_rows"] += [dc("E58999999", "Labour Party", "t", label="Ghost Division",
                                   org="Norfolk County Council")]

        with self.assertRaises(BuildError) as caught:
            build_datasets(**world)

        self.assertIn("E58999999", str(caught.exception))
        self.assertIn("divisions", str(caught.exception))

    def test_shapes_that_do_not_land_in_the_uk_stop_the_build_for_example_degrees_read_as_metres(self):
        world = small_world()
        # a boundary file that is really in longitude/latitude: read as grid metres every vertex collapses to one point
        world["constituency_features"].append({"type": "Feature", "properties": {
            "PCON24CD": "E14000009", "PCON24NM": "Wrong units", "BNG_E": 0, "BNG_N": 0},
            "geometry": poly([[-0.5, 51.4], [-0.2, 51.4], [-0.2, 51.6], [-0.5, 51.6], [-0.5, 51.4]])})
        world["constituency_rows"] = world["constituency_rows"] + [
            ge_row("E14000009", "Wrong units", "Labour", 600), ge_row("E14000009", "Wrong units", "Conservative", 400)]

        with self.assertRaises(BuildError) as caught:
            build_datasets(**world)

        self.assertIn("outside the UK", str(caught.exception))
        self.assertIn("E14000009", str(caught.exception))

    def test_wrong_units_in_the_ward_or_division_files_stop_the_build_too(self):
        degrees = poly([[-0.5, 51.4], [-0.2, 51.4], [-0.2, 51.6], [-0.5, 51.6], [-0.5, 51.4]])
        for layer, name in (("ward_features", "wards"), ("division_features", "divisions")):
            world = local_world()
            world[layer][0]["geometry"] = degrees

            with self.assertRaises(BuildError) as caught:
                build_datasets(**world, limits=Limits(max_unmatched_sales_share=1.0))

            self.assertIn(f"{name}: 1 shapes are outside the UK", str(caught.exception), name)

    def test_the_uk_box_includes_the_far_corners_of_the_real_data(self):
        # the real data spans lon -8.650..1.764 and lat 49.865..60.861 (Scilly and St Kilda to Shetland and Lowestoft)
        for easting, northing in ((90_000, 10_000), (136_000, 906_000), (434_516, 1_180_307), (653_000, 270_000)):
            world = small_world()
            world["constituency_features"][0]["geometry"] = poly(box(easting, northing, 1000))
            build_datasets(**world)

    def test_duplicate_or_missing_shape_codes_stop_the_build(self):
        world = small_world()
        world["constituency_features"].append(pcon_feature("E14000001", "Alderton again", 490000, 155000))
        broken = pcon_feature("", "No Code", 493000, 155000)
        world["constituency_features"].append(broken)

        with self.assertRaises(BuildError) as caught:
            build_datasets(**world)

        message = str(caught.exception)
        self.assertIn("duplicate_shape_code", message)
        self.assertIn("no_code", message)

    def test_an_election_file_that_parses_to_no_seats_at_all_stops_the_build(self):
        world = small_world()
        world["constituency_rows"] = []

        with self.assertRaises(BuildError) as caught:
            build_datasets(**world)

        self.assertIn("no general-election results", str(caught.exception).lower())

    def test_a_failed_build_still_carries_the_full_report_for_diagnosis(self):
        world = small_world()
        world["constituency_rows"] += [ge_row("E14999999", "Nowhere", "Labour", 5)]

        with self.assertRaises(BuildError) as caught:
            build_datasets(**world)

        self.assertEqual(caught.exception.report["general_election"]["seats"], 3)
        self.assertEqual(caught.exception.report["sales"]["total"], len(world["sales"]))

    def test_all_problems_are_listed_together_not_just_the_first(self):
        world = small_world()
        world["constituency_rows"] += [ge_row("E14999999", "Nowhere", "Labour", 5)]
        world["constituency_features"].append(pcon_feature("E14000001", "Dup", 490000, 155000))

        with self.assertRaises(BuildError) as caught:
            build_datasets(**world)

        self.assertIn("E14999999", str(caught.exception))
        self.assertIn("duplicate_shape_code", str(caught.exception))


class FailLoudlyOnQuality(unittest.TestCase):
    def test_a_constituency_with_no_election_result_stops_the_build(self):
        world = small_world()
        world["constituency_rows"] = [r for r in world["constituency_rows"]
                                      if r["Constituency geographic code"] != "E14000002"]

        with self.assertRaises(BuildError) as caught:
            build_datasets(**world)

        self.assertIn("E14000002", str(caught.exception))

    def test_too_many_winners_in_the_neutral_colour_stops_the_build_but_not_at_the_limit(self):
        world = small_world()
        world["constituency_rows"] = [                        # a misspelt party wins seat B: neutral grey
            ge_row("E14000001", "Alderton", "Labour", 600), ge_row("E14000001", "Alderton", "Conservative", 400),
            ge_row("E14000002", "Bexford", "Conservativ", 700), ge_row("E14000002", "Bexford", "Labour", 300)]

        with self.assertRaises(BuildError) as caught:         # 1 of 2 seats = 50% > the default limit
            build_datasets(**world)
        self.assertIn("neutral", str(caught.exception))
        self.assertIn("Conservativ", str(caught.exception))   # names the spelling it could not colour
        passed = build_datasets(**world, limits=Limits(max_neutral_share=0.5))        # exactly at the limit: fine
        self.assertEqual(passed.report["general_election"]["neutral_winners"], {"Conservativ": 1})
        with self.assertRaises(BuildError):
            build_datasets(**world, limits=Limits(max_neutral_share=0.49))

    def test_too_many_sales_with_no_area_stops_the_build_but_not_at_the_limit(self):
        world = small_world()
        world["sales"] = world["sales"] + [sale("ZZ9 9ZZ", 100_000)] * 5     # 5 of 20 sales have no area

        with self.assertRaises(BuildError) as caught:
            build_datasets(**world)                                          # 25% > the default 1%
        self.assertIn("sales", str(caught.exception))
        build_datasets(**world, limits=Limits(max_unmatched_sales_share=0.25))        # at the limit: fine
        with self.assertRaises(BuildError):
            build_datasets(**world, limits=Limits(max_unmatched_sales_share=0.24))

    def test_data_that_does_not_cover_the_whole_12_month_window_stops_the_build(self):
        world = small_world()                                   # window for 2026-09-30 starts 2025-10-01
        world["sales"] = [s for s in world["sales"] if s["date"] >= date(2026, 1, 1)]   # the older year is missing

        with self.assertRaises(BuildError) as caught:
            build_datasets(**world)

        message = str(caught.exception)
        self.assertIn("window", message)
        self.assertIn("2025-10-01", message)

    def test_the_window_must_be_covered_from_its_first_day_exactly(self):
        world = small_world()
        world["sales"] = [s for s in world["sales"] if s["date"] != date(2025, 10, 1)] + [sale("AA1 0AA", 100_000, date(2025, 10, 1))]
        build_datasets(**world)                                 # earliest sale on the first day of the window: fine

        world["sales"] = [s for s in world["sales"] if s["date"] != date(2025, 10, 1)] + [sale("AA1 0AA", 100_000, date(2025, 10, 2))]
        with self.assertRaises(BuildError):                     # one day late: not covered
            build_datasets(**world)

    def test_a_sale_dated_in_the_future_stops_the_build_instead_of_moving_as_of_to_a_wrong_month(self):
        world = small_world()
        world["sales"] = world["sales"] + [sale("AA1 0AA", 100_000, date(2027, 1, 5))]     # a mistyped year
        world["as_of"] = date(2027, 1, 31)

        with self.assertRaises(BuildError) as caught:
            build_datasets(**world, today=date(2026, 11, 14))

        self.assertIn("future", str(caught.exception))
        self.assertIn("2027-01-05", str(caught.exception))
        build_datasets(**world, today=date(2027, 1, 5))         # the same data is fine once that day has arrived

    def test_too_few_priced_constituencies_stops_the_build_but_not_at_the_floor(self):
        world = small_world()
        world["sales"] = [s for s in world["sales"] if not s["postcode"].startswith("AA1")] + [
            sale("AA1 0AA", 100_000, date(2025, 10, 1))]        # Alderton keeps one sale; Bexford keeps its 3: none reach 10
        world["postcodes"]["AA1 0AA"] = record("AA1 0AA", constituency="E14000001")

        with self.assertRaises(BuildError) as caught:
            build_datasets(**world)                             # 0 of 2 constituencies priced: under the default 50%
        self.assertIn("priced", str(caught.exception))

        for i in range(12):                                     # now Alderton has 13 sales: 1 of 2 priced = 50%
            world["sales"].append(sale("AA1 0AA", 100_000 + i, date(2026, 3, 1)))
        build_datasets(**world)                                 # exactly at the floor: fine
        with self.assertRaises(BuildError):
            build_datasets(**world, limits=Limits(min_priced_constituency_share=0.51))

    def test_a_build_with_no_sales_stops_instead_of_making_a_map_with_no_prices(self):
        world = small_world()
        world["sales"] = []

        with self.assertRaises(BuildError) as caught:
            build_datasets(**world)

        self.assertIn("no sales", str(caught.exception))

    def test_the_data_age_limit_is_exactly_62_days_after_the_newest_sale(self):
        world = small_world()                                  # newest sale: 2026-09-20
        world["as_of"] = date(2026, 11, 21)                    # 62 days later: allowed
        build_datasets(**world)

        world["as_of"] = date(2026, 11, 22)                    # 63 days later: too stale
        with self.assertRaises(BuildError):
            build_datasets(**world)

    def test_an_as_of_date_that_does_not_match_the_data_stops_the_build(self):
        world = small_world()                                                # newest sale: 2026-09-20

        world["as_of"] = date(2026, 12, 31)                                  # months after the data ends
        with self.assertRaises(BuildError) as caught:
            build_datasets(**world)
        self.assertIn("as_of", str(caught.exception))

        world["as_of"] = date(2026, 8, 31)                                   # sales exist after as_of
        with self.assertRaises(BuildError) as caught:
            build_datasets(**world)
        self.assertIn("as_of", str(caught.exception))

        world["as_of"] = date(2026, 9, 30)                                   # the end of the data's own month
        build_datasets(**world)


class DivisionPricingByLocation(unittest.TestCase):
    def test_the_report_counts_sales_with_a_division_code_and_how_many_could_be_placed(self):
        built = build_datasets(**local_world())

        self.assertEqual(built.report["sales"]["division_location"]["with_division_code"], 10)
        self.assertEqual(built.report["sales"]["division_location"]["located"], 10)

    def test_division_sales_that_cannot_be_placed_stop_the_build_but_not_at_the_limit(self):
        world = local_world()
        world["postcodes"]["EE5 0EE"] = record("EE5 0EE", easting=999_999, northing=156000, division="E58099999",
                                               constituency="E14000002")       # 1 of the 10 is nowhere near its division

        with self.assertRaises(BuildError) as caught:
            build_datasets(**world)                                             # 9 of 10 placed = 90% < the default 95%
        self.assertIn("divisions", str(caught.exception))
        self.assertIn("9 of 10", str(caught.exception))

        built = build_datasets(**world, limits=Limits(min_division_located_share=0.9))     # exactly at the limit: fine
        report = built.report["sales"]["division_location"]
        self.assertEqual((report["with_division_code"], report["located"]), (10, 9))
        self.assertEqual(report["unmatched_by_reason"]["outside_all_areas"], 1)      # the one placed nowhere is named as such
        with self.assertRaises(BuildError):
            build_datasets(**world, limits=Limits(min_division_located_share=0.91))

    def test_a_sale_with_no_division_code_that_still_lands_in_a_division_is_priced_there_but_not_counted_as_placed(self):
        world = local_world()
        world["postcodes"]["GG7 0GG"] = record("GG7 0GG", easting=491500, northing=156500, division=None,
                                               constituency="E14000002")       # no code, but it IS inside the division
        world["sales"] = world["sales"] + [sale("GG7 0GG", 400_000)]

        built = build_datasets(**world)

        division = built.datasets["divisions"]["features"][0]["properties"]
        self.assertEqual(division["price"]["count"], 11)                         # priced by where it is
        report = built.report["sales"]["division_location"]
        self.assertEqual((report["with_division_code"], report["located"]), (10, 10))   # the share is about coded sales only

    def test_all_division_coordinates_in_the_wrong_system_stop_the_build(self):
        world = local_world()
        for i in range(10):          # every located sale now has coordinates that lie outside every division
            world["postcodes"][f"EE5 {i}EE"]["easting"] = 1.5
            world["postcodes"][f"EE5 {i}EE"]["northing"] = 51.5

        with self.assertRaises(BuildError) as caught:
            build_datasets(**world)

        self.assertIn("0 of 10", str(caught.exception))

    def test_northern_ireland_postcodes_are_never_tested_against_british_national_grid_polygons(self):
        world = local_world()
        # NSPL gives Northern Ireland postcodes IRISH grid references. Here the BT postcode's numbers happen to fall
        # inside the division's British grid polygon: it must still not be counted there.
        world["postcodes"]["BT1 1AA"] = record("BT1 1AA", easting=491500, northing=156500, division=None,
                                               constituency="E14000002")
        world["sales"] = world["sales"] + [sale("BT1 1AA", 999_999)]

        built = build_datasets(**world, limits=Limits(max_unmatched_sales_share=1.0))

        division = built.datasets["divisions"]["features"][0]["properties"]
        self.assertEqual(division["price"], {"median": 304_500, "count": 10})      # the BT sale is not in it
        self.assertEqual(built.report["sales"]["division_location"]["with_division_code"], 10)


class UkBox(unittest.TestCase):
    """The longitude/latitude box that every output vertex must fall in."""

    @staticmethod
    def collection(*named_points):
        return {"features": [{"properties": {"code": code}, "geometry": {"type": "Polygon", "coordinates": [[[lon, lat]]]}}
                             for code, lon, lat in named_points]}

    def test_the_real_extremes_and_the_exact_edges_are_inside(self):
        from votemap.build import UK_BOX, _outside_uk

        west, east, south, north = UK_BOX
        inside = self.collection(("scilly-south", -6.3, 49.865), ("st-kilda-west", -8.65, 57.8), ("lowestoft-east", 1.764, 52.5),
                                 ("shetland-north", -0.8, 60.861), ("w", west, 55), ("e", east, 55), ("s", -3, south), ("n", -3, north))
        self.assertEqual(_outside_uk(inside), [])

    def test_a_point_just_outside_any_edge_is_flagged_and_each_shape_is_reported_once(self):
        from votemap.build import UK_BOX, _outside_uk

        west, east, south, north = UK_BOX
        outside = self.collection(("w", west - 0.01, 55), ("e", east + 0.01, 55), ("s", -3, south - 0.01), ("n", -3, north + 0.01),
                                  ("collapsed", -7.55722, 49.76727), ("ok", -1, 52))
        self.assertEqual(_outside_uk(outside), ["w", "e", "s", "n", "collapsed"])
        twice = {"features": [{"properties": {"code": "X"}, "geometry": {"type": "MultiPolygon", "coordinates": [
            [[[0.0, 0.0], [-3.0, 0.0]]], [[[0.5, 0.5]]]]}}]}
        self.assertEqual(_outside_uk(twice), ["X"])         # several bad vertices, one report

    def test_the_edges_are_where_they_are_meant_to_be_in_literal_degrees_not_relative_to_the_constant(self):
        from votemap.build import _outside_uk

        # A test that derives its points from UK_BOX would move with the constant and prove nothing about it.
        cases = [  # (code, lon, lat, should_be_flagged)
            ("west-out", -9.0, 55.0, True), ("west-in", -8.8, 55.0, False),
            ("east-out", 2.1, 52.0, True), ("east-in", 1.9, 52.0, False),
            ("south-out", -3.0, 49.7, True), ("south-in", -3.0, 49.9, False),
            ("north-out", -1.0, 61.1, True), ("north-in", -1.0, 60.9, False),
        ]
        for code, lon, lat, flagged in cases:
            self.assertEqual(_outside_uk(self.collection((code, lon, lat))), [code] if flagged else [], code)

    def test_a_far_bad_vertex_in_a_later_part_of_a_multipolygon_is_still_found(self):
        from votemap.build import _outside_uk

        multi = {"features": [{"properties": {"code": "ISLES"}, "geometry": {"type": "MultiPolygon", "coordinates": [
            [[[-3.0, 55.0], [-3.1, 55.1]]], [[[-3.2, 55.2], [-30.0, 55.2]]]]}}]}
        self.assertEqual(_outside_uk(multi), ["ISLES"])


class GeneralElectionVoteShares(unittest.TestCase):
    def test_a_seats_party_votes_are_summed_across_its_candidates_and_the_total_is_every_vote(self):
        world = small_world()
        world["constituency_rows"] = [ge_row("E14000001", "Alderton", "Labour", 600), ge_row("E14000001", "Alderton", "Independent", 150),
                                      ge_row("E14000001", "Alderton", "Independent", 50),
                                      ge_row("E14000002", "Bexford", "Conservative", 700), ge_row("E14000002", "Bexford", "Labour", 300)]

        built = build_datasets(**world)

        by_code = {f["properties"]["code"]: f["properties"]["election"] for f in built.datasets["constituencies"]["features"]}
        self.assertEqual(by_code["E14000001"]["votes"], {"Labour": 600, "Independent": 200})
        self.assertEqual(by_code["E14000001"]["total"], 800)
        self.assertEqual(by_code["E14000002"]["total"], 1000)

    def test_a_tied_seat_still_carries_its_votes(self):
        world = small_world()
        world["constituency_rows"] = [ge_row("E14000001", "Alderton", "Labour", 500), ge_row("E14000001", "Alderton", "Conservative", 500),
                                      ge_row("E14000002", "Bexford", "Conservative", 700), ge_row("E14000002", "Bexford", "Labour", 300)]

        built = build_datasets(**world)

        tied = next(f["properties"]["election"] for f in built.datasets["constituencies"]["features"]
                    if f["properties"]["code"] == "E14000001")
        self.assertEqual((tied["status"], tied["votes"], tied["total"]), ("tie", {"Labour": 500, "Conservative": 500}, 1000))


class RoundingAndEdges(unittest.TestCase):
    def test_a_margin_that_does_not_divide_evenly_is_rounded_to_one_decimal_place(self):
        world = small_world()
        world["constituency_rows"] = [ge_row("E14000001", "Alderton", "Labour", 200),
                                      ge_row("E14000001", "Alderton", "Conservative", 100),
                                      ge_row("E14000002", "Bexford", "Conservative", 700),
                                      ge_row("E14000002", "Bexford", "Labour", 300)]

        built = build_datasets(**world)

        by_code = {f["properties"]["code"]: f["properties"] for f in built.datasets["constituencies"]["features"]}
        self.assertEqual(by_code["E14000001"]["election"]["margin_pct"], 33.3)     # 100 / 300 = 33.333...

    def test_a_recovered_ballot_never_overwrites_a_division_that_already_has_a_coded_result(self):
        world = local_world()
        world["local_rows"] = world["local_rows"] + [
            dc("E58000001", "Labour Party", "t", org="Norfolk County Council", label="Norfolk Division",
               ballot="local.norfolk.coded.2026-05-07"),                       # already coded: must win
        ]

        built = build_datasets(**world)

        division = built.datasets["divisions"]["features"][0]["properties"]
        self.assertEqual(division["election"]["winner"], "Labour")
        self.assertEqual(division["election"]["seats"], {"Labour": 1})

    def test_sales_outside_the_division_or_without_coordinates_are_not_counted_in_it(self):
        world = local_world()
        world["postcodes"]["FF6 0FF"] = record("FF6 0FF", easting=600000, northing=156000)   # far away
        world["postcodes"]["FF6 1FF"] = record("FF6 1FF", easting=None, northing=156000)     # no grid reference
        world["postcodes"]["FF6 2FF"] = record("FF6 2FF", easting=491500, northing=900000)   # right easting, wrong northing
        world["sales"] += [sale("FF6 0FF", 999_999), sale("FF6 1FF", 999_999), sale("FF6 2FF", 999_999),
                           sale("NOT IN LOOKUP", 999_999)]

        # this test adds deliberate junk sales, so it is not about the unmatched-sales guard: tolerate them
        built = build_datasets(**world, limits=Limits(max_unmatched_sales_share=1.0))

        price = built.datasets["divisions"]["features"][0]["properties"]["price"]
        self.assertEqual(price, {"median": 304_500, "count": 10})


class LocalDatasets(unittest.TestCase):
    def test_wards_get_local_results_and_code_based_prices_and_no_election_wards_stay_on_the_map(self):
        built = build_datasets(**local_world())

        by_code = {f["properties"]["code"]: f["properties"] for f in built.datasets["wards"]["features"]}

        self.assertEqual(set(by_code), {"E05000001", "E05000002", "S13000001"})
        self.assertEqual(by_code["E05000001"]["election"], {
            "status": "won", "winner": "Labour", "colour": "#E4003B", "seats": {"Labour": 1},
            "votes": {"Labour": 500, "Reform UK": 500}, "total": 1000})
        self.assertEqual(by_code["E05000002"]["election"], {
            "status": "split", "winner": None, "colour": "#BDBDBD", "seats": {"Green Party": 1, "Reform UK": 1},
            "votes": {"Green Party": 500, "Reform UK": 500}, "total": 1000})
        self.assertIsNone(by_code["S13000001"]["election"])            # no election this year
        self.assertEqual(by_code["E05000001"]["price"], {"median": 200_000, "count": 11})
        self.assertEqual(by_code["E05000002"]["price"], {"median": None, "count": 2})
        self.assertIsNone(by_code["S13000001"]["price"])
        self.assertEqual(set(by_code["E05000001"]), {"code", "name", "context", "election", "price"})
        self.assertEqual(by_code["E05000001"]["context"], "Somewhere")     # the council: tells same-named wards apart

    def test_a_division_ballot_with_no_code_is_recovered_by_name_and_priced_by_location(self):
        built = build_datasets(**local_world())

        divisions = built.datasets["divisions"]["features"]

        self.assertEqual(len(divisions), 1)
        props = divisions[0]["properties"]
        self.assertEqual(props["code"], "E58000001")
        self.assertEqual(props["context"], "Norfolk")                  # the county, found from where the division is
        self.assertEqual(props["election"]["winner"], "Reform UK")
        self.assertEqual(props["election"]["colour"], "#12B6CF")
        # prices come from where the postcodes ARE, not from the (stale) division code the lookup carries
        self.assertEqual(props["price"], {"median": 304_500, "count": 10})
        # and divisions are never mixed into the ward layer, nor wards into the division layer
        self.assertNotIn("E58000001", {f["properties"]["code"] for f in built.datasets["wards"]["features"]})


if __name__ == "__main__":
    unittest.main()
