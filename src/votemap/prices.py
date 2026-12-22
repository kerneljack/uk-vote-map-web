import calendar
from collections import defaultdict
from datetime import date, timedelta


def window_start(as_of):
    """First day of the 12-month window ending on as_of (inclusive).

    A month-end as_of (what the build always uses) means 12 whole calendar months: the window starts on the 1st of the
    month after the same month a year earlier. Counting back a day at a time would, for 28 Feb 2025, start on 29 Feb 2024."""
    if as_of.day == calendar.monthrange(as_of.year, as_of.month)[1]:
        return date(as_of.year - 1 + (as_of.month == 12), as_of.month % 12 + 1, 1)
    last_year = as_of.year - 1
    day = min(as_of.day, calendar.monthrange(last_year, as_of.month)[1])  # 29 Feb -> 28 Feb
    return date(last_year, as_of.month, day) + timedelta(days=1)


def median_half_up(prices):
    """Median of whole-pound prices; a half-pound result rounds up (not to even)."""
    ordered = sorted(prices)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid] + 1) // 2


def median_price_by_area(assigned, as_of, min_sales=10):
    start = window_start(as_of)
    prices = defaultdict(list)
    for s, area in assigned:
        in_window = prices[area]  # every area seen is reported, even with 0 recent sales
        if start <= s["date"] <= as_of:
            in_window.append(s["price"])
    return {
        area: {
            "median": median_half_up(p) if len(p) >= min_sales else None,
            "count": len(p),
        }
        for area, p in prices.items()
    }
