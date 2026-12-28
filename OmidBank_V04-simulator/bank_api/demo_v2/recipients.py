"""Read-only delivery identities for the fixture's external payees.

A simulated recipient never acquires a login, deposit, or access to order history.
"""
from ..external_destinations import KEY as DIRECTORY
from . import MARKER, PROFILES


def external_identity(state, national):
    if not state.get(MARKER, {}).get("simulationOnly"):
        return None
    for entry in state[DIRECTORY]["entries"].values():
        if not (entry.get("simulationOnly") and entry["settlement"].get("_seeded_contact")):
            continue
        suffix = entry["id"].removeprefix("SIMCONTACT-")
        if len(suffix) == 2 and suffix.isdigit() and national == "00001000" + suffix:
            return entry["beneficiary"]["customerFullName"], "090000100" + suffix
    return None


def delivery_address(state, postal_code):
    if state.get(MARKER, {}).get("simulationOnly"):
        for _, province, city, address, code in PROFILES.values():
            if code == postal_code:
                return dict(province=province, city=city, address=address, houseNumber="۱۶", floor="۲")
    # Any other syntactically valid code returns an explicitly synthetic preview.
    return dict(province="تهران", city="تهران", address="خیابان نمونه، کوچه امید (آزمایشی)",
                houseNumber="۱۲", floor="۱")
