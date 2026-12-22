import argparse
import json
import sys
from pathlib import Path

from votemap.build import BuildError, build_datasets
from votemap.files import read_csv_rows, read_geojson_features, read_nspl_zip, read_price_paid
from votemap.join import normalise_postcode
from votemap.output import OutputError, latest_month_end, write_site_data

EXIT_OK, EXIT_BAD_BUILD, EXIT_BAD_INPUT = 0, 1, 2


def _parser():
    p = argparse.ArgumentParser(prog="build_map", description="Build the map data files from the downloaded sources.")
    p.add_argument("--price-paid", nargs="+", required=True, help="Land Registry pp-YYYY.csv files (no header row)")
    p.add_argument("--nspl", required=True, help="the NSPL zip (read in place, not extracted)")
    p.add_argument("--general-election", required=True, help="Commons Library candidate-level results CSV")
    p.add_argument("--local-election", required=True, help="Democracy Club results CSV (with the gss column)")
    p.add_argument("--constituencies", required=True, help="ONS Westminster constituencies GeoJSON")
    p.add_argument("--wards", required=True, help="ONS wards GeoJSON")
    p.add_argument("--divisions", required=True, help="ONS county electoral divisions GeoJSON")
    p.add_argument("--counties", required=True, help="ONS counties and unitary authorities GeoJSON")
    p.add_argument("--out", required=True, help="folder for the finished data files (replaced as a whole)")
    return p


def _summary(as_of, report, ppd):
    lines = [f"Built the map data as of {as_of}"]
    lines.append(f"sales: {report['sales']['total']:,} kept of {ppd.total_rows:,} rows; "
                 f"dropped by reason {ppd.dropped}; with no constituency {report['sales']['without_constituency']}")
    ge = report["general_election"]
    lines.append(f"general election: {ge['seats']} seats; winners with no party colour {ge['neutral_winners']}")
    local = report["local"]
    lines.append(f"local elections: {local['recovered_ballots']} ballots recovered by name; "
                 f"{len(local['no_code_left'])} still without a code; {len(local['excluded_by_elections'])} by-election "
                 f"ballots excluded; other problems {local['other_problems']}")
    for name, d in report["datasets"].items():
        lines.append(f"{name}: {d}")
    return "\n".join(lines)


def main(argv):
    args = _parser().parse_args(argv)
    needed = [*args.price_paid, args.nspl, args.general_election, args.local_election,
              args.constituencies, args.wards, args.divisions, args.counties]
    absent = [path for path in needed if not Path(path).is_file()]
    if absent:
        print(f"cannot find: {', '.join(absent)}", file=sys.stderr)
        return EXIT_BAD_INPUT
    try:
        ppd = read_price_paid(args.price_paid)
        as_of = latest_month_end(ppd.sales)
        wanted = {normalise_postcode(s["postcode"]) for s in ppd.sales} - {None}
        built = build_datasets(
            as_of=as_of, sales=ppd.sales, postcodes=read_nspl_zip(args.nspl, wanted),
            constituency_rows=read_csv_rows(args.general_election),
            constituency_features=read_geojson_features(args.constituencies),
            local_rows=read_csv_rows(args.local_election),
            ward_features=read_geojson_features(args.wards),
            division_features=read_geojson_features(args.divisions),
            county_features=read_geojson_features(args.counties))
    except BuildError as error:
        print(str(error), file=sys.stderr)
        print("report: " + json.dumps(error.report, default=str), file=sys.stderr)
        return EXIT_BAD_BUILD
    except (ValueError, OSError, KeyError) as error:
        print(f"cannot use the inputs: {error!r}", file=sys.stderr)
        return EXIT_BAD_INPUT
    try:
        write_site_data(built, args.out, as_of)
    except OutputError as error:
        print(str(error), file=sys.stderr)
        return EXIT_BAD_INPUT
    print(_summary(as_of, built.report, ppd))
    print(f"wrote {args.out}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
