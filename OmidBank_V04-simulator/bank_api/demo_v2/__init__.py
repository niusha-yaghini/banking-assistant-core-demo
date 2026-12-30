"""Opt-in, versioned demo migration. Run once in StateStore's startup transaction."""
from datetime import datetime

MARKER = "_omidbank_showcase_v2"
# Opening liquidity for repeated demonstrations (IRR), independent of transfer limits.
PROFILES = {
    "demo1": ((25_000_000_000, 32_000_000_000), "تهران", "تهران", "بلوار نمونه، کوچه سرو", "1000000001"),
    "demo2": ((36_000_000_000, 22_000_000_000), "البرز", "کرج", "خیابان نمونه، کوچه بهار", "1000000002"),
}


def participants(state, fixture):
    if (not fixture or fixture.get("simulationOnly") is not True or fixture.get("fixtureVersion") != 4
            or fixture.get("richDemoSeed") != 1):
        return []
    selected = []
    for template in fixture["users"]:
        owner, username = template["nationalCode"], template["userName"]
        user = state["users"].get(owner)
        aliases = fixture["sepahDemoAliases"].get(owner, [])
        if (username not in PROFILES or owner != username[4:].zfill(10) or not user
                or user["userName"] != username or user["id"] != int(owner)
                or len(user["deposits"]) != 2 or len(aliases) != 2):
            return []
        accounts = []
        for pair in aliases:
            matched = [a for a in user["deposits"] if a["depositNumber"] in pair["account"]
                       and a["depositIban"] in pair["iban"] and a["depositState"] == "OPEN"
                       and type(a["balance"]) is type(a["availableBalance"]) is int
                       and 0 <= a["availableBalance"] <= a["balance"]]
            if len(matched) != 1 or matched[0] in accounts:
                return []
            accounts.append(matched[0])
        selected.append((owner, user, *accounts, template))
    return selected if len(selected) == 2 and selected[0][0] != selected[1][0] else []


def install(state, fixture, now=None):
    from . import gifts, portfolio, vehicles
    from .ledger import Journal, TEHRAN

    users = participants(state, fixture)
    if MARKER in state:
        return vehicles.install(state, users, state[MARKER], now or datetime.now(TEHRAN))
    if not users:
        return False
    journal = Journal(state, now or datetime.now(TEHRAN))
    accounts = []
    contacts = ["SIMCONTACT-" + entry["id"].rsplit("-", 1)[-1]
                for entry in fixture.get("seededBeneficiaries", []) if entry.get("simulationOnly")][:4]
    for owner, user, daily, savings, template in users:
        targets, province, city, address, postal = PROFILES[user["userName"]]
        accounts.extend(zip((daily, savings), targets))
        info = user["customerInfo"]
        user["_fixture"]["province"] = province
        info.update(cityName=city, address=address, postCode=postal,
                    email=f'{user["userName"]}@example.invalid')
        daily["depositTypeTitle"] = "قرض‌الحسنه جاری بدون دسته‌چک"
        savings["depositTypeTitle"] = "قرض‌الحسنه پس‌انداز"
        portfolio.loans(journal, owner, user, daily, template)
        portfolio.household(journal, owner, user, daily, savings, contacts)
    for index, (owner, user, daily, _, _) in enumerate(users):
        gifts.orders(journal, owner, user, daily, users[1-index][0])
    adjustments = journal.apply(accounts)
    state[MARKER] = dict(simulationOnly=True, installedAt=journal.now.isoformat(),
                         transactions=len(journal.entries), openingAdjustments=adjustments)
    vehicles.install(state, users, state[MARKER], journal.now)
    return True
