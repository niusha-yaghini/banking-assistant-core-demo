"""Local examples use IRR. Nominal amounts and dates are synthetic, not a quotation from Sepah."""
from datetime import timedelta
from random import Random

from .. import installment_schedule as schedule
from ..demo_loans import STATE_KEY as LOANS
from ..external_destinations import KEY as DIRECTORY
from .ledger import local_day, local_time


def declaration(number, month, day, amounts):
    items = []
    for index, value in enumerate(amounts):
        year, m = divmod(month + index, 12)
        items.append(dict(installment_id=f"sim-inst-{number}-{index + 1}", sequence=index + 1,
                          calendar="JALALI", due_date=f"{year:04d}-{m + 1:02d}-{day:02d}",
                          original_amount_irr=value))
    return dict(loan_number=number, currency="IRR", allocation_policy="EXACT_TARGET", items=items)


def loans(journal, owner, user, daily, fixture):
    saved = journal.state[LOANS][schedule.STATE_KEY]["schedules"].setdefault(owner, {})
    # Only the matching legacy three-payment fixture lacked an explicit schedule.
    # Preserve any prior payments, their dates and every previously declared maturity.
    for number, template in fixture["loans"].items():
        existing = user["loans"].get(number)
        if number in saved or not existing or len(template["rows"]) != 3:
            continue
        amounts = [row["payedAmount"] + row["unpaidAmount"] for row in template["rows"]]
        contract = declaration(number, journal.month - 1, 21, amounts)
        if schedule._loan_matches(existing, contract, {daily["depositNumber"]}):
            saved[number] = contract

    index = user["id"]
    number = f"L{index}006"
    if number in saved or any(number in u["loans"] for u in journal.state["users"].values()):
        raise ValueError("Demo loan number already assigned")
    monthly = 125_000_000 if index == 1 else 78_000_000
    product = "نگین امید زرین" if index == 1 else "نگین امید"
    first = journal.month - 6
    contract = declaration(number, first, 12, [monthly] * 24)
    rows = []
    for i, item in enumerate(contract["items"]):
        day = local_day(first+i, 12)
        # One arrear, a partial payment and an upcoming installment are deliberately distinct.
        paid = monthly if i < 4 or i == 6 else monthly // 4 if i == 4 else 0
        when = local_time(day-timedelta(days=1), 9+index, 17+i)
        if when >= journal.now:
            paid = 0
        if paid:
            journal.post(when, owner, daily, paid, "installment", f"پرداخت قسط {i+1} تسهیلات {product}",
                         pay_id=number, counterparty="بانک سپه")
        rows.append(dict(payStatus=1 if paid == monthly else 2 if paid else 0, penaltyAmount=0,
                         unpaidAmount=monthly-paid, payedAmount=paid,
                         delayDay=max(0, (journal.now.date()-day).days) if paid < monthly else 0,
                         payDate=when.isoformat() if paid else None))
    user["loans"][number] = dict(amount=monthly*len(rows), depositNumber=daily["depositNumber"],
                                 auto=False, rows=rows)
    user["_fixture"]["loans"][number] = dict(displayNumber=f"{first//12}{index:02d}{int(number[1:]):08d}",
        productName=f"قرض‌الحسنه {product} ۲۴ ماهه", contractType="قرض‌الحسنه")
    saved[number] = contract
    if schedule.project(journal.state, owner, number)["availability"] != "AVAILABLE":
        raise ValueError("Invalid demo schedule")


def household(journal, owner, user, daily, savings, contacts):
    index = user["id"]
    rng = Random(f"sepah-v2-{index}")
    salary = 685_000_000 if index == 1 else 493_000_000
    employer = "شرکت نمونه راهکار آفتاب" if index == 1 else "مؤسسه نمونه روشنا"
    directory = journal.state[DIRECTORY]["entries"].values()
    recipients = {row["id"]: row for row in directory if row["settlement"].get("_seeded_contact")}
    known = [recipients[name] for name in contacts if name in recipients]
    for age in range(6, -1, -1):
        month = journal.month - age

        def at(day, hour):
            return local_time(local_day(month, day), hour, rng.randrange(60))

        def expense(day, hour, kind, low, high, name, memo):
            journal.post(at(day, hour), owner, daily, rng.randint(low, high)*10_000, kind, memo, counterparty=name)

        journal.post(at(1, 7), owner, daily, salary - (35_000_000 if age >= 3 else 0), "salary",
                     "واریز حقوق و مزایا", incoming=True, counterparty=employer)
        if (month + index) % 2:
            journal.post(at(16, 11), owner, daily, rng.randint(310, 940)*100_000, "income",
                         "واریز کارانه پروژه", incoming=True, counterparty=employer)
        journal.post(at(3, 10), owner, daily, (160 if index == 1 else 125)*1_000_000, "rent",
                     "اجاره ماهانه مسکن", counterparty="اجاره مسکن")
        journal.post(at(4, 17), owner, daily, rng.randint(30, 65)*1_000_000, "own",
                     "انتقال به حساب اندوخته", destination=(savings, owner))
        expense(5, 13, "bill", 180, 680, "توزیع برق", "پرداخت قبض برق")
        expense(6, 8, "transport", 65, 180, "حمل‌ونقل شهری", "شارژ کارت مترو")
        expense(10, 19, "pharmacy", 220, 970, "داروخانه مهر", "خرید از داروخانه")
        expense(14, 14, "restaurant", 310, 1080, "رستوران بهار", "خرید از رستوران")
        expense(17, 18, "bill", 120, 450, "ارتباطات", "پرداخت قبض تلفن و اینترنت")
        expense(24, 21, "online_purchase", 620, 4800, "فروشگاه اینترنتی", "خرید اینترنتی لوازم خانه")
        for day in (2, 9, 15, 22, 28):
            expense(day, rng.randrange(15, 22), "purchase", 380, 2350, "فروشگاه محله", "خرید روزانه سوپرمارکت")
        if age in (2, 4):
            journal.post(at(19, 11), owner, savings, rng.randint(28, 54)*1_000_000, "withdrawal",
                         "برداشت برای هزینه سفر", counterparty="دفتر خدمات سفر")
        if known:
            recipient = known[(age+index-1) % len(known)]
            journal.post(at(8, 15), owner, daily, rng.randint(12, 72)*1_000_000, "paya",
                         "تسویه هزینه مشترک", destination=(recipient["settlement"], recipient["id"]))
    # These are genuine entries in the simulated journal, independent of questions asked later.
    yesterday = journal.now.date()-timedelta(days=1)
    journal.post(local_time(yesterday, 8, 21), owner, daily, rng.randint(80, 170)*10_000,
                 "transport", "کرایه تاکسی اینترنتی", counterparty="حمل‌ونقل شهری")
    journal.post(local_time(yesterday, 19, 42), owner, daily, rng.randint(430, 890)*10_000,
                 "purchase", "خرید از نانوایی و سوپرمارکت", counterparty="فروشگاه محله")
    journal.post(journal.now-timedelta(minutes=46), owner, daily, rng.randint(105, 240)*10_000,
                 "purchase", "خرید از فروشگاه", counterparty="فروشگاه روز")
