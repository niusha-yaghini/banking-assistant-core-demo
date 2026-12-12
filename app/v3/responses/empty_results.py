"""Deterministic explanations; never widen a user query implicitly."""
def explain_empty(data):
    reason=data.get('empty_reason')
    if reason=='OUTSIDE_ACCESS_WINDOW':
        return 'بازه درخواستی خارج از محدوده داده‌های قابل دسترسی است.'
    if reason=='NO_ROWS_IN_SCOPE':
        return 'در بازه یا مجموعه داده درخواستی رکوردی موجود نیست.'
    if reason=='FILTER_NO_MATCH':
        return 'در داده‌های قابل دسترسی رکوردی مطابق همه شروط انتخاب‌شده یافت نشد. در صورت تمایل می‌توانید شرایط بررسی را تغییر دهید.'
    return 'رکوردی مطابق شرایط در داده‌های موجود یافت نشد.'
