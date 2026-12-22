from dataclasses import dataclass, field
from datetime import date


@dataclass
class PricePaidSales:
    sales: list = field(default_factory=list)
    dropped: dict = field(default_factory=dict)   # reason -> number of rows (a row is counted once)


def _sale(row):
    """(sale, None) for a usable row, or (None, reason). Checks run in a fixed order."""
    if len(row) < 15:
        return None, "malformed_row"
    if len(row) > 15 and row[15] == "D":
        return None, "deleted"
    if row[14] == "B":
        return None, "category_b"
    if row[14] != "A":
        return None, "unknown_category"
    if not (row[1].isascii() and row[1].isdigit()) or int(row[1]) <= 0:
        return None, "bad_price"
    try:
        when = date.fromisoformat(row[2][:10])
    except ValueError:
        return None, "bad_date"
    return {"postcode": row[3], "price": int(row[1]), "date": when, "type": row[4]}, None


def parse_price_paid(rows):
    result = PricePaidSales()
    for row in rows:
        sale, reason = _sale(row)
        if reason:
            result.dropped[reason] = result.dropped.get(reason, 0) + 1
        else:
            result.sales.append(sale)
    return result
