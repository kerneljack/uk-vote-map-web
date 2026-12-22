"""The command line, end to end, on tiny files in the real formats (no network, nothing downloaded).

Run: PYTHONPATH=src python3 -m pytest -q tests
"""
import contextlib
import csv
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from votemap.cli import main

PPD_COLUMNS = 16


def box(e, n, size):
    return [[e, n], [e + size, n], [e + size, n + size], [e, n + size], [e, n]]


def collection(features):
    return {"type": "FeatureCollection", "crs": {"type": "name", "properties": {"name": "EPSG:27700"}}, "features": features}


def write_world(directory, newest_sale="2026-09-20", extra_ge_seat=None):
    d = Path(directory)
    pcon = collection([
        {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [box(484000, 155000, 2000)]},
         "properties": {"PCON24CD": "E14000001", "PCON24NM": "Alderton", "BNG_E": 485000, "BNG_N": 156000}},
        {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [box(487000, 155000, 2000)]},
         "properties": {"PCON24CD": "E14000002", "PCON24NM": "Bexford", "BNG_E": 488000, "BNG_N": 156000}}])
    (d / "pcon.geojson").write_text(json.dumps(pcon))
    for name in ("wards", "divisions", "counties"):
        (d / f"{name}.geojson").write_text(json.dumps(collection([])))

    ge_fields = ["Constituency geographic code", "Constituency name", "Main party name", "Adjunct party name",
                 "Candidate vote count", "Candidate is standing as Commons Speaker",
                 "Candidate is standing as independent", "Candidate is notional political party aggregate"]
    seats = [("E14000001", "Alderton", "Labour", 600), ("E14000001", "Alderton", "Conservative", 400),
             ("E14000002", "Bexford", "Conservative", 700), ("E14000002", "Bexford", "Labour", 300)]
    if extra_ge_seat:
        seats.append(extra_ge_seat)
    with open(d / "ge.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(ge_fields)
        for code, name, party, votes in seats:
            w.writerow([code, name, party, "", votes, "false", "false", "false"])

    dc_fields = ["ballot_paper_id", "election_date", "gss", "party_name", "votes_cast", "elected",
                 "seats_contested", "cancelled_poll", "by_election", "person_name", "organisation_name", "post_label"]
    with open(d / "local.csv", "w", newline="", encoding="utf-8-sig") as f:
        csv.writer(f).writerow(dc_fields)

    nspl = io.StringIO()
    w = csv.writer(nspl)
    w.writerow(["pcds", "doterm", "wd26cd", "pcon24cd", "ced25cd", "east1m", "north1m"])
    ppd_rows = []
    for i in range(12):
        pc = f"AA1 {i}AA"
        w.writerow([pc, "", "S99999999", "E14000001", "S99999999", "485000", "156000"])
        when = newest_sale if i == 0 else ("2025-10-01" if i == 1 else "2026-03-01")   # 2025-10-01: the window's first day
        ppd_rows.append(["{ID}", str(100_000 + i * 10_000), f"{when} 00:00", pc, "T", "N", "F", "1", "", "ST", "",
                         "TOWN", "D", "C", "A", "A"])
    with zipfile.ZipFile(d / "nspl.zip", "w") as z:
        z.writestr("Data/NSPL_AUG_2026_UK.csv", nspl.getvalue())
    with open(d / "pp-2026.csv", "w", newline="", encoding="utf-8") as f:
        csv.writer(f, quoting=csv.QUOTE_ALL).writerows(ppd_rows)


def run(directory, out, *extra):
    d = Path(directory)
    args = ["--price-paid", str(d / "pp-2026.csv"), "--nspl", str(d / "nspl.zip"),
            "--general-election", str(d / "ge.csv"), "--local-election", str(d / "local.csv"),
            "--constituencies", str(d / "pcon.geojson"), "--wards", str(d / "wards.geojson"),
            "--divisions", str(d / "divisions.geojson"), "--counties", str(d / "counties.geojson"),
            "--out", str(out), *extra]
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = main(args)
    return code, stdout.getvalue(), stderr.getvalue()


class CommandLine(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.out = self.dir / "site" / "data"

    def test_a_good_run_exits_0_derives_as_of_from_the_data_and_writes_every_file(self):
        write_world(self.dir)

        code, stdout, stderr = run(self.dir, self.out)

        self.assertEqual((code, stderr), (0, ""))
        self.assertEqual(json.loads((self.out / "meta.json").read_text(encoding="utf-8"))["as_of"], "2026-09-30")
        self.assertTrue((self.out / "counties.geojson").exists() and (self.out / "counties.geojson.gz").exists(),
                        "the county outlines are written with the rest")
        features = json.loads((self.out / "constituencies.geojson").read_text(encoding="utf-8"))["features"]
        alderton = next(f for f in features if f["properties"]["code"] == "E14000001")["properties"]
        self.assertEqual(alderton["price"], {"median": 155_000, "count": 12})
        self.assertEqual(alderton["election"]["winner"], "Labour")
        self.assertIn("as of 2026-09-30", stdout)
        self.assertIn("constituencies", stdout)

    def test_a_bad_build_exits_1_says_why_and_writes_nothing(self):
        write_world(self.dir, extra_ge_seat=("E14999999", "Nowhere", "Labour", 5))   # a result with no shape

        code, stdout, stderr = run(self.dir, self.out)

        self.assertEqual(code, 1)
        self.assertIn("E14999999", stderr)
        self.assertIn("wrong map", stderr)
        self.assertFalse(self.out.exists(), "a failed build must not leave a half-built site")

    def test_a_failed_run_leaves_the_previous_good_site_data_untouched(self):
        write_world(self.dir)
        self.assertEqual(run(self.dir, self.out)[0], 0)
        before = {p.name: p.read_bytes() for p in self.out.iterdir()}
        write_world(self.dir, extra_ge_seat=("E14999999", "Nowhere", "Labour", 5))

        self.assertEqual(run(self.dir, self.out)[0], 1)

        self.assertEqual({p.name: p.read_bytes() for p in self.out.iterdir()}, before)

    def test_an_unusable_input_exits_2_and_writes_nothing(self):
        write_world(self.dir)
        with zipfile.ZipFile(self.dir / "nspl.zip", "w") as z:          # the wrong release: no data file inside
            z.writestr("Data/SOMETHING_ELSE.csv", "x")

        code, stdout, stderr = run(self.dir, self.out)

        self.assertEqual(code, 2)
        self.assertIn("NSPL", stderr)
        self.assertFalse(self.out.exists())

    def test_a_later_out_overrides_an_earlier_one_which_is_how_docker_compose_redirects_build_sh(self):
        # scripts/build.sh passes its own --out and then "$@"; docker-compose.yml appends --out /out/data
        write_world(self.dir)
        elsewhere = self.dir / "elsewhere" / "data"

        code, _, _ = run(self.dir, self.out, "--out", str(elsewhere))

        self.assertEqual(code, 0)
        self.assertTrue((elsewhere / "meta.json").exists(), "the later --out is the one that is written")
        self.assertFalse(self.out.exists(), "the earlier --out is not written")

    def test_a_missing_input_file_exits_2_with_a_clear_message(self):
        write_world(self.dir)
        (self.dir / "nspl.zip").unlink()

        code, stdout, stderr = run(self.dir, self.out)

        self.assertEqual(code, 2)
        self.assertIn("nspl.zip", stderr)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
