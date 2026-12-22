"""Seam 10b: choosing as_of, and writing the finished datasets to disk safely.

Run: PYTHONPATH=src python3 -m pytest -q tests
"""
import json
import os
import tempfile
import unittest
from unittest import mock
from datetime import date
from pathlib import Path

from votemap.build import Built
from votemap.output import OutputError, latest_month_end, write_site_data


def sale(when):
    return {"postcode": "AA1 1AA", "price": 1, "date": when, "type": "T"}


class AsOfDate(unittest.TestCase):
    def test_it_is_the_last_day_of_the_month_of_the_newest_sale_never_today(self):
        cases = [
            ([date(2026, 9, 20), date(2025, 1, 5)], date(2026, 9, 30)),
            ([date(2026, 12, 1)], date(2026, 12, 31)),            # December rolls the year correctly
            ([date(2028, 2, 3)], date(2028, 2, 29)),              # leap year
            ([date(2027, 2, 28)], date(2027, 2, 28)),             # not a leap year
            ([date(2026, 4, 30)], date(2026, 4, 30)),             # already the last day
        ]
        for dates, expected in cases:
            self.assertEqual(latest_month_end([sale(d) for d in dates]), expected, dates)

    def test_no_sales_is_an_error_not_a_guess(self):
        with self.assertRaises(ValueError):
            latest_month_end([])


def built(**extra):
    collection = lambda name: {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"code": "X1", "name": name, "election": None, "price": None},
         "geometry": {"type": "Polygon", "coordinates": [[[-1.0, 51.0], [-1.0, 51.1], [-0.9, 51.1], [-1.0, 51.0]]]}}]}
    b = Built(datasets={"constituencies": collection("Sinn Féin Pen-y-Bont ar Ogwr"),
                        "wards": collection("Ward"), "divisions": collection("Division"),
                        "counties": {"type": "FeatureCollection", "features": []}},
              report={"sales": {"total": 3}})
    b.datasets.update(extra)
    return b


class WritingTheSite(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def test_all_files_are_written_compact_valid_utf8_json_with_the_as_of_date(self):
        write_site_data(built(), self.dir, as_of=date(2026, 9, 30))

        plain = ["build-report.json", "constituencies.geojson", "counties.geojson", "divisions.geojson", "meta.json", "wards.geojson"]
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), sorted(plain + [f"{n}.gz" for n in plain]))
        raw = (self.dir / "constituencies.geojson").read_bytes()
        text = raw.decode("utf-8")                              # valid UTF-8
        self.assertIn("Sinn Féin Pen-y-Bont ar Ogwr", text)     # accents kept, not \u-escaped
        self.assertNotIn(", ", text)                            # compact separators
        self.assertNotIn(": ", text)
        self.assertEqual(json.loads(text)["features"][0]["properties"]["code"], "X1")
        self.assertEqual(json.loads((self.dir / "meta.json").read_text(encoding="utf-8"))["as_of"], "2026-09-30")
        self.assertEqual(json.loads((self.dir / "build-report.json").read_text(encoding="utf-8"))["sales"]["total"], 3)

    def test_every_data_file_also_gets_a_precompressed_copy_that_decompresses_to_the_same_bytes(self):
        import gzip

        write_site_data(built(), self.dir, as_of=date(2026, 9, 30))

        for name in ("constituencies.geojson", "wards.geojson", "divisions.geojson", "counties.geojson", "meta.json", "build-report.json"):
            compressed = (self.dir / f"{name}.gz").read_bytes()
            self.assertEqual(gzip.decompress(compressed), (self.dir / name).read_bytes(), name)
            self.assertEqual(compressed[:2], b"\x1f\x8b", f"{name}.gz must be a real gzip file")
        self.assertEqual(sorted(p.name for p in self.dir.iterdir() if p.suffix == ".gz"),
                         sorted(f"{n}.gz" for n in ("build-report.json", "constituencies.geojson", "counties.geojson",
                                                    "divisions.geojson", "meta.json", "wards.geojson")))

    def test_the_compressed_copies_are_byte_for_byte_reproducible_so_nothing_changes_for_no_reason(self):
        write_site_data(built(), self.dir / "one", as_of=date(2026, 9, 30))
        write_site_data(built(), self.dir / "two", as_of=date(2026, 9, 30))

        for name in ("constituencies.geojson.gz", "meta.json.gz"):
            self.assertEqual((self.dir / "one" / name).read_bytes(), (self.dir / "two" / name).read_bytes(), name)
            self.assertEqual((self.dir / "one" / name).read_bytes()[4:8], b"\x00\x00\x00\x00", "no timestamp in the gzip header")

    def test_the_compressed_copies_are_part_of_the_all_or_nothing_swap(self):
        write_site_data(built(), self.dir, as_of=date(2026, 9, 30))
        before = {p.name: p.read_bytes() for p in self.dir.iterdir()}

        broken = built(wards={"type": "FeatureCollection", "features": [{"properties": {"x": {1, 2}}}]})
        with self.assertRaises(OutputError):
            write_site_data(broken, self.dir, as_of=date(2027, 1, 31))

        self.assertEqual({p.name: p.read_bytes() for p in self.dir.iterdir()}, before)     # .gz files untouched too

    def test_meta_carries_the_party_colours_so_the_page_never_keeps_its_own_copy_of_the_table(self):
        from votemap.shading import NO_RESULT_GREY, OTHER_COLOUR, PARTY_COLOURS

        write_site_data(built(), self.dir, as_of=date(2026, 9, 30))

        meta = json.loads((self.dir / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["party_colours"], PARTY_COLOURS)
        self.assertEqual(meta["other_colour"], OTHER_COLOUR)
        self.assertEqual(meta["no_result_colour"], NO_RESULT_GREY)
        self.assertEqual(meta["party_colours"]["Labour"], "#E4003B")      # a literal spot check, not just equality
        self.assertEqual(meta["party_colours"]["Sinn Féin"], "#326760")   # accents survive the round trip

    def test_nothing_is_replaced_when_any_file_cannot_be_written_and_no_temp_files_are_left(self):
        write_site_data(built(), self.dir, as_of=date(2026, 9, 30))
        before = {p.name: p.read_bytes() for p in self.dir.iterdir()}

        broken = built(wards={"type": "FeatureCollection", "features": [{"properties": {"x": {1, 2}}}]})   # a set: not JSON
        with self.assertRaises(OutputError):
            write_site_data(broken, self.dir, as_of=date(2027, 1, 31))

        self.assertEqual({p.name: p.read_bytes() for p in self.dir.iterdir()}, before)

    def test_a_second_successful_run_replaces_the_first_completely(self):
        target = self.dir / "data"
        write_site_data(built(), target, as_of=date(2026, 9, 30))
        (target / "stray-old-file.json").write_text("left from the first run")

        write_site_data(built(), target, as_of=date(2026, 10, 31))

        self.assertEqual(json.loads((target / "meta.json").read_text(encoding="utf-8"))["as_of"], "2026-10-31")
        self.assertFalse((target / "stray-old-file.json").exists())
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["data"])

    def test_a_disk_error_while_writing_leaves_the_old_site_data_whole_and_no_debris(self):
        target = self.dir / "data"
        write_site_data(built(), target, as_of=date(2026, 9, 30))
        before = {p.name: p.read_bytes() for p in target.iterdir()}

        real, calls = Path.write_bytes, []

        def flaky(path, data):
            calls.append(path)
            if len(calls) == 3:
                raise OSError("disk full")
            return real(path, data)

        with mock.patch.object(Path, "write_bytes", flaky), self.assertRaises(OutputError):
            write_site_data(built(), target, as_of=date(2027, 1, 31))

        self.assertEqual({p.name: p.read_bytes() for p in target.iterdir()}, before)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["data"])     # no .new / .old left behind

    def test_a_failure_during_the_final_swap_restores_the_old_data_and_leaves_no_debris(self):
        target = self.dir / "data"
        write_site_data(built(), target, as_of=date(2026, 9, 30))
        before = {p.name: p.read_bytes() for p in target.iterdir()}

        real, calls = os.replace, []

        def flaky(src, dst):
            calls.append((src, dst))
            if len(calls) == 2:                      # the second rename: new data into place
                raise OSError("swap failed")
            return real(src, dst)

        with mock.patch("votemap.output.os.replace", flaky), self.assertRaises(OutputError):
            write_site_data(built(), target, as_of=date(2027, 1, 31))

        self.assertEqual({p.name: p.read_bytes() for p in target.iterdir()}, before)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["data"])

    def test_leftovers_from_a_crashed_earlier_run_do_not_get_in_the_way(self):
        target = self.dir / "data"
        (self.dir / ".data.new").mkdir()
        (self.dir / ".data.new" / "stale.txt").write_text("old crash")
        (self.dir / ".data.old").mkdir()

        write_site_data(built(), target, as_of=date(2026, 9, 30))

        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["data"])
        self.assertTrue((target / "meta.json").exists())
        self.assertFalse((target / "stale.txt").exists())

    def test_a_missing_dataset_is_refused_before_anything_is_written(self):
        incomplete = built()
        del incomplete.datasets["divisions"]

        with self.assertRaises(OutputError):
            write_site_data(incomplete, self.dir, as_of=date(2026, 9, 30))

        self.assertEqual(list(self.dir.iterdir()), [])

    def test_the_county_outlines_are_required_like_every_other_dataset(self):
        incomplete = built()
        del incomplete.datasets["counties"]

        with self.assertRaises(OutputError):
            write_site_data(incomplete, self.dir, as_of=date(2026, 9, 30))

        self.assertEqual(list(self.dir.iterdir()), [])

    def test_the_output_directory_is_created_when_it_does_not_exist(self):
        target = self.dir / "site" / "data"

        write_site_data(built(), target, as_of=date(2026, 9, 30))

        self.assertTrue((target / "meta.json").exists())


if __name__ == "__main__":
    unittest.main()
