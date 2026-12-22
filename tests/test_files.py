"""Seam 10c: reading the real file formats (tiny files in the same shape as the real downloads).

Run: PYTHONPATH=src python3 -m pytest -q tests
"""
import csv
import io
import json
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path

from votemap.files import read_csv_rows, read_geojson_features, read_nspl_zip, read_price_paid


class Files(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def test_csv_with_a_byte_order_mark_gives_clean_column_names(self):
        path = self.dir / "ge.csv"
        path.write_bytes("﻿Constituency name,Main party name\r\nAldershot,Sinn Féin\r\n".encode("utf-8"))

        rows = read_csv_rows(path)

        self.assertEqual(rows, [{"Constituency name": "Aldershot", "Main party name": "Sinn Féin"}])

    def test_price_paid_files_have_no_header_and_are_parsed_and_counted_across_several_files(self):
        def line(price, when, postcode, category):
            return ["{ID}", price, f"{when} 00:00", postcode, "T", "N", "F", "1", "", "ST", "", "TOWN", "D", "C", category, "A"]
        for name, rows in (("pp-2025.csv", [line("100000", "2025-11-01", "AA1 1AA", "A"), line("5", "2025-11-02", "AA1 1AB", "B")]),
                           ("pp-2026.csv", [line("200000", "2026-03-04", "BB2 2BB", "A"), line("x", "2026-03-05", "BB2 2BC", "A"),
                                            line("9", "2026-03-06", "BB2 2BD", "B")])):
            with open(self.dir / name, "w", newline="", encoding="utf-8") as f:
                csv.writer(f, quoting=csv.QUOTE_ALL).writerows(rows)

        result = read_price_paid([self.dir / "pp-2025.csv", self.dir / "pp-2026.csv"])

        self.assertEqual([(s["postcode"], s["price"], s["date"]) for s in result.sales],
                         [("AA1 1AA", 100_000, date(2025, 11, 1)), ("BB2 2BB", 200_000, date(2026, 3, 4))])
        self.assertEqual(result.dropped, {"category_b": 2, "bad_price": 1})     # category B in BOTH files: summed
        self.assertEqual(result.total_rows, 5)

    def test_the_nspl_is_read_from_inside_the_zip_and_only_wanted_postcodes_are_kept(self):
        header = ["pcds", "doterm", "wd26cd", "pcon24cd", "ced25cd", "east1m", "north1m"]
        text = io.StringIO()
        w = csv.writer(text)
        w.writerow(header)
        w.writerow(["AA1 1AA", "", "E05000001", "E14000001", "E58000001", "435000", "0210000"])
        w.writerow(["ZZ9 9ZZ", "", "E05000009", "E14000009", "E58000009", "1", "1"])      # not wanted
        w.writerow(["BT1 1AA", "", "N08000001", "N06000001", "N99999999", "1", "1"])      # not wanted
        zpath = self.dir / "NSPL.zip"
        with zipfile.ZipFile(zpath, "w") as z:
            z.writestr("Data/NSPL_AUG_2026_UK.csv", "﻿" + text.getvalue())
            z.writestr("User Guide/readme.txt", "not data")

        records = read_nspl_zip(zpath, wanted={"AA1 1AA"})

        self.assertEqual(list(records), ["AA1 1AA"])
        self.assertEqual(records["AA1 1AA"]["northing"], 210000)
        self.assertEqual(records["AA1 1AA"]["ward"], "E05000001")

    def test_a_zip_with_the_data_file_missing_is_an_error_not_an_empty_lookup(self):
        zpath = self.dir / "bad.zip"
        with zipfile.ZipFile(zpath, "w") as z:
            z.writestr("Data/something_else.csv", "x")

        with self.assertRaises(ValueError):
            read_nspl_zip(zpath, wanted={"AA1 1AA"})

    def test_only_files_declared_as_british_national_grid_are_accepted(self):
        feature = {"type": "Feature", "properties": {}, "geometry": None}

        def write(name, crs):
            body = {"type": "FeatureCollection", "features": [feature]}
            if crs is not None:
                body["crs"] = {"type": "name", "properties": {"name": crs}}
            path = self.dir / name
            path.write_text(json.dumps(body))
            return path

        self.assertEqual(len(read_geojson_features(write("a.geojson", "EPSG:27700"))), 1)
        self.assertEqual(len(read_geojson_features(write("b.geojson", "urn:ogc:def:crs:EPSG::27700"))), 1)
        # ONS also publishes these files in longitude/latitude. Read as metres they would collapse to a single point.
        for wrong in ("EPSG:4326", "urn:ogc:def:crs:OGC:1.3:CRS84", "EPSG:3857", "EPSG:29902", "EPSG:277001", ""):
            with self.assertRaises(ValueError, msg=wrong) as caught:
                read_geojson_features(write("c.geojson", wrong))
            self.assertIn("27700", str(caught.exception))
        with self.assertRaises(ValueError) as caught:               # no crs member at all: GeoJSON's default is WGS84
            read_geojson_features(write("d.geojson", None))
        self.assertIn("27700", str(caught.exception))

    def test_geojson_features_are_returned_and_other_json_shapes_are_refused(self):
        good = self.dir / "a.geojson"
        good.write_text(json.dumps({"type": "FeatureCollection", "crs": {"type": "name", "properties": {"name": "EPSG:27700"}},
                                    "features": [{"type": "Feature", "properties": {}, "geometry": None}]}))
        bad = self.dir / "b.geojson"
        bad.write_text(json.dumps({"type": "Feature"}))

        self.assertEqual(len(read_geojson_features(good)), 1)
        with self.assertRaises(ValueError):
            read_geojson_features(bad)


if __name__ == "__main__":
    unittest.main()
