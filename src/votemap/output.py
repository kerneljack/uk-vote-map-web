import calendar
import gzip
import json
import os
import shutil
from pathlib import Path

from votemap.shading import NO_RESULT_GREY, OTHER_COLOUR, PARTY_COLOURS

REQUIRED_DATASETS = ("constituencies", "wards", "divisions", "counties")


class OutputError(Exception):
    pass


def latest_month_end(sales):
    """The last day of the month of the newest sale: the right as_of for monthly-published data."""
    if not sales:
        raise ValueError("no sales: cannot work out an as_of date")
    newest = max(s["date"] for s in sales)
    return newest.replace(day=calendar.monthrange(newest.year, newest.month)[1])


def _json(value):
    try:
        # compact separators keep the files small; ensure_ascii=False keeps names like Sinn Féin readable
        return json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    except (TypeError, ValueError) as error:
        raise OutputError(f"cannot write this as JSON: {error}") from error


def write_site_data(built, directory, as_of):
    """Write every dataset plus meta and the report, or change nothing.

    All JSON is built in memory first. Files are written into a fresh sibling folder, and only then is it
    swapped in for the old one (the old one is put back if the swap fails)."""
    missing = [name for name in REQUIRED_DATASETS if name not in built.datasets]
    if missing:
        raise OutputError(f"datasets missing from the build: {missing}")

    files = {f"{name}.geojson": _json(built.datasets[name]) for name in REQUIRED_DATASETS}
    files["meta.json"] = _json({
        "as_of": as_of.isoformat(),
        # the page reads the party colours from here, so it never keeps its own copy of the table
        "party_colours": PARTY_COLOURS, "other_colour": OTHER_COLOUR, "no_result_colour": NO_RESULT_GREY,
    })
    files["build-report.json"] = _json(built.report)
    # A precompressed copy of every file, for Nginx's gzip_static: a Pi should never compress 25 MB per request.
    # mtime=0 keeps the bytes identical from run to run, so an unchanged file stays unchanged.
    files.update({f"{name}.gz": gzip.compress(data, compresslevel=9, mtime=0) for name, data in list(files.items())})

    directory = Path(directory)
    parent = directory.parent
    new, old = parent / f".{directory.name}.new", parent / f".{directory.name}.old"
    parent.mkdir(parents=True, exist_ok=True)
    for leftover in (new, old):            # debris from an earlier crashed run
        shutil.rmtree(leftover, ignore_errors=True)
    try:
        new.mkdir()
        for name, data in files.items():
            (new / name).write_bytes(data)
        if directory.exists():
            os.replace(directory, old)
        try:
            os.replace(new, directory)
        except OSError:
            if old.exists():               # put the previous data back
                os.replace(old, directory)
            raise
    except OSError as error:
        raise OutputError(f"could not write the site data: {error}") from error
    finally:
        for leftover in (new, old):
            shutil.rmtree(leftover, ignore_errors=True)
