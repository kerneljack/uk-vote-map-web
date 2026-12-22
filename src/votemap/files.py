import csv
import io
import json
import zipfile
from dataclasses import dataclass, field

from votemap.nspl import load_postcodes
from votemap.price_paid import parse_price_paid

NSPL_MEMBER = "Data/NSPL_AUG_2026_UK.csv"


@dataclass
class PricePaidFiles:
    sales: list = field(default_factory=list)
    dropped: dict = field(default_factory=dict)
    total_rows: int = 0


def read_csv_rows(path):
    """Every row as a dict; utf-8-sig drops a leading byte order mark from the first column name."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def read_price_paid(paths):
    """Land Registry files have no header row. Streams each file; counts every dropped row by reason."""
    result = PricePaidFiles()
    for path in paths:
        with open(path, newline="", encoding="utf-8") as f:
            rows = list(csv.reader(f))
        parsed = parse_price_paid(rows)
        result.sales += parsed.sales
        result.total_rows += len(rows)
        for reason, n in parsed.dropped.items():
            result.dropped[reason] = result.dropped.get(reason, 0) + n
    return result


def read_nspl_zip(path, wanted):
    """Reads the NSPL straight from the zip (nothing is extracted); keeps only the wanted postcodes."""
    with zipfile.ZipFile(path) as z:
        if NSPL_MEMBER not in z.namelist():
            raise ValueError(f"{NSPL_MEMBER} is not in {path}: is this the right NSPL release?")
        with z.open(NSPL_MEMBER) as raw:
            rows = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline=""))
            return load_postcodes(rows, wanted)


BRITISH_NATIONAL_GRID = ("EPSG:27700", "urn:ogc:def:crs:EPSG::27700")


def read_geojson_features(path):
    """The features of an ONS boundary file, which MUST declare British National Grid (EPSG:27700).

    ONS also publishes the same files in longitude/latitude. Read as grid metres those collapse to a single point and
    every area would silently lose its prices, so a file that does not declare EPSG:27700 is refused."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or data.get("type") != "FeatureCollection":
        raise ValueError(f"{path} is not a GeoJSON FeatureCollection")
    crs = data.get("crs")
    name = crs.get("properties", {}).get("name") if isinstance(crs, dict) else None
    if name not in BRITISH_NATIONAL_GRID:
        raise ValueError(f"{path} must declare EPSG:27700 (British National Grid) but its crs is {name!r}: "
                         "download the British National Grid version of the boundary file")
    return data["features"]
