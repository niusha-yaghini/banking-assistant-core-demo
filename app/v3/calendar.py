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
    y,m,d = jalali_parts(value)
    return f'{y:04d}/{m:02d}/{d:02d}'.translate(_DIGITS)
