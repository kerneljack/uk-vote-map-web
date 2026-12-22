from votemap.join import normalise_postcode


def _code(value):
    """A real area code, or None for blank or the 'no area' placeholder (S99999999, E99999999...)."""
    value = (value or "").strip()
    if not value or value[1:] == "99999999":
        return None
    return value


def _grid(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def postcode_record(row):
    postcode = normalise_postcode(row["pcds"])
    if postcode is None:
        return None
    return {
        "postcode": postcode,
        "ward": _code(row["wd26cd"]),
        "constituency": _code(row["pcon24cd"]),
        "division": _code(row["ced25cd"]),
        "easting": _grid(row["east1m"]),
        "northing": _grid(row["north1m"]),
        "live": not row["doterm"].strip(),
    }


def load_postcodes(rows, wanted):
    """{postcode: record} for the wanted postcodes only; a live record beats a terminated one."""
    records = {}
    for row in rows:
        record = postcode_record(row)
        if record is None or record["postcode"] not in wanted:
            continue
        kept = records.get(record["postcode"])
        if kept is None or (not kept["live"] and record["live"]):
            records[record["postcode"]] = record
    return records
