PARTY_COLOURS = {
    "Conservative": "#0087DC",
    "Labour": "#E4003B",
    "Liberal Democrat": "#FAA61A",
    "Reform UK": "#12B6CF",
    "Green Party": "#02A95B",
    "Scottish National Party": "#FFF95D",
    "Plaid Cymru": "#005B54",
    "Sinn Féin": "#326760",
    "Democratic Unionist Party": "#D46A4C",
    "Social Democratic & Labour Party": "#2AA82C",
    "Alliance": "#F6CB2F",
    "Traditional Unionist Voice": "#0C3A6A",
    "Ulster Unionist Party": "#48A5EE",
}
OTHER_COLOUR = "#6D6D6D"   # independents, the Speaker, and any party we do not recognise

NO_RESULT_GREY = "#BDBDBD"
FULL_STRENGTH_MARGIN_PCT = 30.0   # a margin this big or more shows the full party colour
MIN_STRENGTH = 0.25               # a razor-thin margin still shows a visible tint


def blend_with_white(hex_colour, strength):
    channels = [int(hex_colour[i:i + 2], 16) for i in (1, 3, 5)]
    mixed = [int(255 * (1 - strength) + c * strength + 0.5) for c in channels]
    return "#" + "".join(f"{c:02X}" for c in mixed)


def undecided(status, margin_votes=0):
    return {"status": status, "winner": None, "margin_votes": margin_votes,
            "margin_pct": 0.0, "colour": NO_RESULT_GREY}


def local_colour(ward):
    """A won ward is its party's colour at full strength; a split or odd result is the no-winner grey."""
    winner = ward.get("winner")
    if ward.get("status") != "won" or winner is None:
        return NO_RESULT_GREY
    return PARTY_COLOURS.get(winner, OTHER_COLOUR)


def shade_constituency(candidates):
    ranked = sorted(candidates, key=lambda c: c["votes"], reverse=True)
    total = sum(c["votes"] for c in candidates)
    if not ranked or total == 0:
        return undecided("no_result")
    winner = ranked[0]
    runner_up_votes = ranked[1]["votes"] if len(ranked) > 1 else 0
    margin_votes = winner["votes"] - runner_up_votes
    if margin_votes == 0:
        return undecided("tie")
    margin_pct = 100 * margin_votes / total
    strength = MIN_STRENGTH + (1 - MIN_STRENGTH) * min(margin_pct / FULL_STRENGTH_MARGIN_PCT, 1)
    return {
        "status": "won",
        "winner": winner["party"],
        "margin_votes": margin_votes,
        "margin_pct": margin_pct,
        "colour": blend_with_white(PARTY_COLOURS.get(winner["party"], OTHER_COLOUR), strength),
    }
