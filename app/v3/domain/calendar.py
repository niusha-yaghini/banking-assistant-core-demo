"""Convert typed Gregorian business dates for Persian display; storage stays ISO."""
from datetime import date

_DIGITS = str.maketrans('0123456789','۰۱۲۳۴۵۶۷۸۹')


def jalali_parts(value):
    g = date.fromisoformat(value) if isinstance(value,str) else value
    gy, gm, gd = g.year, g.month, g.day
    cumulative = (0,31,59,90,120,151,181,212,243,273,304,334)
    gy2 = gy + (gm > 2)
    days = 355666 + 365*gy + (gy2+3)//4 - (gy2+99)//100 + (gy2+399)//400 + gd + cumulative[gm-1]
    jy = -1595 + 33*(days//12053)
    days %= 12053
    jy += 4*(days//1461)
    days %= 1461
    if days > 365:
        jy += (days-1)//365
        days = (days-1)%365
    if days < 186:
        return jy, 1+days//31, 1+days%31
    return jy, 7+(days-186)//30, 1+(days-186)%30


def jalali_display(value):
    if value is None: return 'سررسید نامشخص'
    y,m,d = jalali_parts(value)
    return f'{y:04d}/{m:02d}/{d:02d}'.translate(_DIGITS)


def jalali_to_date(year, month, day):
    """Inverse of the existing display calendar, bounded to its tested range."""
    from datetime import timedelta
    if not (1278 <= year <= 1478 and 1 <= month <= 12 and 1 <= day <= 31):
        raise ValueError('Invalid Jalali date')
    lo, hi = date(year+621, 1, 1), date(year+622, 12, 31)
    target = (year, month, day)
    while lo <= hi:
        mid = lo + (hi-lo)//2
        parts = jalali_parts(mid)
        if parts == target: return mid
        if parts < target: lo = mid + timedelta(days=1)
        else: hi = mid - timedelta(days=1)
    raise ValueError('Invalid Jalali date')


def resolve_period(period, anchor, *, full_current=False):
    """Resolve semantic dates against the authoritative snapshot day, never model clock."""
    from datetime import timedelta
    from calendar import monthrange
    if period is None: raise ValueError('Missing period')
    if getattr(period, 'kind', None) is None:
        return date.fromisoformat(period.from_date), date.fromisoformat(period.to)
    kind = period.kind
    if kind == 'TODAY': return anchor, anchor
    if kind == 'YESTERDAY': return anchor-timedelta(days=1), anchor-timedelta(days=1)
    if kind == 'LAST_N':
        if period.unit == 'DAY': return anchor-timedelta(days=period.amount-1), anchor
        if period.unit == 'WEEK': return anchor-timedelta(days=period.amount*7-1), anchor
        # Match the existing snapshot access window for rolling calendar months.
        y,m = divmod(anchor.year*12+anchor.month-1-period.amount,12)
        return date(y,m+1,min(anchor.day,monthrange(y,m+1)[1])),anchor
    y,m,_ = jalali_parts(anchor)
    if kind in ('CURRENT_WEEK','PREVIOUS_WEEK'):
        # Iranian calendar week begins Saturday. Current period is through the snapshot day.
        start=anchor-timedelta(days=(anchor.weekday()-5)%7)
        return (start,start+timedelta(days=6) if full_current else anchor) if kind=='CURRENT_WEEK' else (start-timedelta(days=7),start-timedelta(days=1))
    if kind == 'CURRENT_MONTH':
        return jalali_to_date(y,m,1), (jalali_to_date(y+(m==12),m%12+1,1)-timedelta(days=1) if full_current else anchor)
    if kind == 'NEXT_MONTH':
        y,m0=divmod(y*12+m,12); m=m0+1
        return jalali_to_date(y,m,1),jalali_to_date(y+(m==12),m%12+1,1)-timedelta(days=1)
    if kind == 'YEAR_TO_DATE': return jalali_to_date(y,1,1),anchor
    if kind == 'PREVIOUS_MONTH':
        y,m0 = divmod(y*12+m-2,12); m=m0+1
    else:
        if period.year is not None: y=period.year
        elif period.month>m: y-=1
        m=period.month
    start=jalali_to_date(y,m,1)
    end=jalali_to_date(y+(m==12),m%12+1,1)-timedelta(days=1)
    return start,end
