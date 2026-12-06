"""Calendar boundaries for typed transaction queries, using Tehran civil dates."""

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


try:
    TEHRAN = ZoneInfo("Asia/Tehran")
    _HISTORICAL_ZONE = True
except ZoneInfoNotFoundError:
    TEHRAN = timezone(timedelta(hours=3, minutes=30))
    _HISTORICAL_ZONE = False

# Years at which the Persian calendar's leap-year cycle changes.
_BREAKS = (-61, 9, 38, 199, 426, 686, 756, 818, 1111, 1181, 1210, 1635, 2060)
_DAY = timedelta(days=1)


def _new_year(year: int) -> date:
    if not 1200 <= year <= 1601:
        raise ValueError("Persian year outside supported range.")
    previous, leap_days = _BREAKS[0], -14
    for boundary in _BREAKS[1:]:
        jump = boundary - previous
        if year < boundary:
            break
        leap_days += (jump // 33) * 8 + (jump % 33) // 4
        previous = boundary
    offset = year - previous
    leap_days += (offset // 33) * 8 + (offset % 33 + 3) // 4
    if jump % 33 == 4 and jump - offset == 4:
        leap_days += 1
    gregorian_year = year + 621
    gregorian_leaps = gregorian_year // 4 - ((gregorian_year // 100 + 1) * 3) // 4 - 150
    return date(gregorian_year, 3, 20 + leap_days - gregorian_leaps)


def persian_month_start(year: int, month: int) -> date:
    offset = (month - 1) * 31 if month <= 7 else 186 + (month - 7) * 30
    return _new_year(year) + timedelta(days=offset)


def persian_parts(day: date) -> tuple[int, int, int]:
    year = day.year - 621
    if day < _new_year(year):
        year -= 1
    elapsed = (day - _new_year(year)).days
    month = 1 + elapsed // 31 if elapsed < 186 else min(12, 7 + (elapsed - 186) // 30)
    return year, month, (day - persian_month_start(year, month)).days + 1


def shift_persian_month(year: int, month: int, offset: int) -> tuple[int, int]:
    shifted_year, shifted_month = divmod(year * 12 + month - 1 + offset, 12)
    return shifted_year, shifted_month + 1


def tehran_today(now: datetime) -> date:
    return now.astimezone(TEHRAN).date()


def parse_date(value: str, calendar: str, *, today: date | None = None,
               end_of_month: bool = False) -> date:
    """Resolve typed numeric dates; missing years use the current civil year.

    YYYY-MM-DD or MM-DD specify a day; YYYY-MM or MM specify a month.
    Month precision resolves to the first or last day according to its bound.
    LAST_YEAR- prefixes a yearless date; TODAY and MONTH_START are civil anchors.
    """
    from .persian_text import fold_digits

    if calendar not in {"PERSIAN", "GREGORIAN"}:
        raise ValueError("Invalid calendar.")
    value = fold_digits(value.strip()).replace("/", "-")
    if value in {"TODAY", "MONTH_START"}:
        if today is None:
            raise ValueError("Missing civil date.")
        if value == "TODAY":
            return today
        if calendar == "GREGORIAN":
            return today.replace(day=1)
        year, month, _ = persian_parts(today)
        return persian_month_start(year, month)
    previous_year = value.startswith("LAST_YEAR-")
    if previous_year:
        value = value.removeprefix("LAST_YEAR-")
    fields = value.split("-")
    if not all(item.isascii() and item.isdecimal() for item in fields):
        raise ValueError("Invalid calendar date.")
    explicit_year = len(fields[0]) == 4
    if explicit_year:
        if previous_year or len(fields) not in (2, 3):
            raise ValueError("Invalid calendar date.")
        year = int(fields.pop(0))
    else:
        if today is None or len(fields) not in (1, 2):
            raise ValueError("Missing calendar year.")
        year = today.year if calendar == "GREGORIAN" else persian_parts(today)[0]
        if previous_year:
            year -= 1
    if any(len(item) > 2 for item in fields):
        raise ValueError("Invalid calendar date.")
    month = int(fields[0])
    if not 1 <= month <= 12:
        raise ValueError("Invalid calendar month.")
    if calendar == "GREGORIAN":
        first = date(year, month, 1)
        if len(fields) == 2:
            return date(year, month, int(fields[1]))
        if not end_of_month:
            return first
        next_year, next_month = shift_persian_month(year, month, 1)
        return date(next_year, next_month, 1) - _DAY
    first = persian_month_start(year, month)
    next_month = persian_month_start(*shift_persian_month(year, month, 1))
    if len(fields) == 1:
        return next_month - _DAY if end_of_month else first
    day = int(fields[1])
    if not 1 <= day <= (next_month - first).days:
        raise ValueError("Invalid Persian date.")
    return first + timedelta(days=day - 1)


def format_calendar_date(day: date, calendar: str) -> str:
    year, month, number = (day.year, day.month, day.day) if calendar == "GREGORIAN" else persian_parts(day)
    return f"{year:04d}/{month:02d}/{number:02d}"


def transaction_bounds(query, now: datetime) -> tuple[date | None, date | None]:
    """Return a half-open local-date interval. Rolling days include today."""
    today = tehran_today(now)
    period = query.period
    if period in (None, "ALL_TIME"):
        return None, None
    if period == "CUSTOM":
        start = parse_date(query.start_date, query.date_calendar or "PERSIAN", today=today)
        end = parse_date(query.end_date, query.date_calendar or "PERSIAN", today=today, end_of_month=True)
        if end < start or (not _HISTORICAL_ZONE and start < date(2023, 1, 1)):
            raise ValueError("Invalid or unsupported Tehran date range.")
        return start, end + _DAY
    if period == "ROLLING_DAYS":
        return today - timedelta(days=query.days - 1), today + _DAY
    if period == "TODAY":
        return today, today + _DAY
    if period == "YESTERDAY":
        return today - _DAY, today
    if period in {"THIS_WEEK", "LAST_WEEK"}:
        start = today - timedelta(days=(today.weekday() - 5) % 7)
        if period == "LAST_WEEK":
            start -= timedelta(days=7)
        return start, start + timedelta(days=7)
    year, month, _ = persian_parts(today)
    if period in {"THIS_YEAR", "LAST_YEAR"}:
        year -= period == "LAST_YEAR"
        return _new_year(year), _new_year(year + 1)
    if period == "LAST_MONTH":
        year, month = shift_persian_month(year, month, -1)
    return persian_month_start(year, month), persian_month_start(*shift_persian_month(year, month, 1))
