from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
CRON_DAYS = {"SUN": 0, "MON": 1, "TUE": 2, "WED": 3, "THU": 4, "FRI": 5, "SAT": 6}
UTC_ALIASES = {"UTC", "Etc/UTC", "GMT", "Etc/GMT", "Z", "Zulu", "Universal", "Etc/Universal"}
WINTER_MONDAY, SUMMER_MONDAY = date(2026, 1, 5), date(2026, 7, 6)
MARKS = "¹²³⁴⁵⁶⁷⁸⁹"
MOST_TIMES_A_ROW = 4
EMPTY = "–"


def to_table(rules, zone=None) -> str:
    if not rules:
        return ""
    zone = zone or display_zone(rules)
    grid, notes = _rows(rules, zone)
    lines = ["**When PROD changes** (%s)" % zone, "", _line(grid[0]), _line(["---"] * len(grid[0]))]
    lines += [_line(row) for row in grid[1:]]
    return "\n".join(lines + ([""] + notes if notes else []))


def to_grid(rules, zone=None) -> list:
    if not rules:
        return []
    return _rows(rules, zone or display_zone(rules))[0]


def display_zone(rules) -> str:
    zones = [_zone_name(r.tz) for r in rules]
    if len(set(zones)) == 1:
        return zones[0]
    return next((z for z in zones if z != "UTC"), "UTC")


def _zone_name(tz):
    return "UTC" if tz in UTC_ALIASES else tz


def _line(cells):
    return "| " + " | ".join(cells) + " |" if cells[0] else "| | " + " | ".join(cells[1:]) + " |"


def _rows(rules, zone):
    bands, notes = {}, []
    for rule in rules:
        for label, days, text, note in _entries(rule, zone):
            if note and note not in notes:
                notes.append(note)
            if note:
                label += MARKS[notes.index(note) % len(MARKS)]
            if days:
                cells = bands.setdefault(label, [[] for _ in DAYS])
                for day in days:
                    if text not in cells[day]:
                        cells[day].append(text)
    rows = [[label] + [", ".join(c) or EMPTY for c in cells] for label, cells in sorted(bands.items(), key=_band_order)]
    others = "blocked" if any(r.kind == "allow" for r in rules) else "manual only"
    marked = ["%s %s" % (MARKS[i % len(MARKS)], n) for i, n in enumerate(notes)]
    return [[""] + DAYS] + rows + [["other hours"] + [others] * len(DAYS)], marked + _one_time(rules, zone)


def _band_order(item):
    label = item[0]
    return (not label[:1].isdigit(), label)


def _entries(rule, zone):
    if rule.kind == "fire":
        return _fires(rule, zone)
    return [_window(rule, zone, w) for w in rule.windows if w[0] == "weekly"]


def _one_time(rules, zone):
    return ["%s %s – %s%s (%s)." % (_verb(r), w[1], w[2], "" if _zone_name(r.tz) == zone else " " + r.tz, _name(r))
            for r in rules for w in r.windows if w[0] == "once"]


def _verb(rule):
    return "allowed" if rule.kind == "allow" else "blocked"


def _name(rule):
    return rule.source.rsplit("/", 1)[-1].split(":", 1)[-1]


def _fires(rule, zone):
    fields = rule.cron.split()
    if len(fields) != 5:
        return [("cron %s" % rule.cron, range(7), _fire_text(rule), None)]
    minute, hour, day_of_month, month, weekday = fields
    times = [(h, m) for h in _expand(hour, 0, 23) for m in _expand(minute, 0, 59)]
    days = _cron_days(weekday)
    every_day = (day_of_month, month) == ("*", "*")
    if len(times) > MOST_TIMES_A_ROW or not every_day:
        return [("cron " + " ".join(fields[:2] if every_day else fields[:4]), days, _fire_text(rule), None)]
    what = "%s fires" % _name(rule)
    return [(clock, [shifted], _fire_text(rule), note)
            for h, m in times for day in days
            for shifted, clock, note in [_convert(rule, zone, what, day, h, m)]]


def _fire_text(rule):
    if rule.source.startswith("automation:"):
        return "ships"
    return "runs " + _name(rule)


def _window(rule, zone, window):
    _, days, start, end = window
    picked = [DAYS.index(d.title()) for d in days.split(",") if d.title() in DAYS]
    sh, sm = (int(p) for p in start.split(":"))
    eh, em = (int(p) for p in end.split(":"))
    what = "%s %s" % (_name(rule), "starts")
    moved = [_convert(rule, zone, what, day, sh, sm) for day in picked]
    end_clock = _convert(rule, zone, what, 0, eh % 24, em)[1].replace("00:00", "24:00")
    note = moved[0][2] if moved else None
    return ("%s–%s" % (moved[0][1] if moved else start, end_clock), [d for d, _, _ in moved], _verb(rule), note)


def _expand(field, low, high):
    values = set()
    for part in field.split(","):
        span, _, step = part.partition("/")
        if span == "*":
            first, last = low, high
        elif "-" in span:
            first, last = (int(v) for v in span.split("-"))
        else:
            first = last = int(span)
            if step:
                last = high
        values.update(range(first, last + 1, int(step or 1)))
    return sorted(values)


def _cron_days(field):
    for name, number in CRON_DAYS.items():
        field = field.upper().replace(name, str(number))
    return sorted({(d - 1) % 7 for d in _expand(field, 0, 7)})


def _convert(rule, zone, what, day, hour, minute):
    source, target = ZoneInfo(_zone_name(rule.tz)), ZoneInfo(zone)
    winter, summer = (datetime.combine(monday + timedelta(days=day), datetime.min.time())
                      .replace(hour=hour, minute=minute, tzinfo=source).astimezone(target)
                      for monday in (WINTER_MONDAY, SUMMER_MONDAY))
    clock = "%02d:%02d" % (winter.hour, winter.minute)
    if (winter.hour, winter.minute) == (summer.hour, summer.minute):
        return winter.weekday(), clock, None
    return winter.weekday(), clock, "%s at %02d:%02d %s: %s %s in winter, %02d:%02d in summer." % (
        what, hour, minute, _zone_name(rule.tz), clock, zone, summer.hour, summer.minute)
