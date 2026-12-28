"""Synthetic implementations of the six newly supplied DOCX service families."""
from __future__ import annotations

from ..contracts import OPERATIONS


def dispatch(sim, op, payload, state, user, national, session, tracking=None):
    from .mobile_card import dispatch as mobile_card
    from .facility import dispatch as facility
    from .gift import dispatch as gift
    from .cheque import dispatch as cheque
    path = OPERATIONS[op]['path']
    if path.startswith('/vas/v2/WebView/'):
        # Never return a real third-party login link or fetch any URL from a simulator.
        return {'url': 'https://webview.example.invalid/simulator/' + path.rsplit('/', 1)[-1]}
    if '/MobileTransfer/' in path or '/Card/ChangeCardStatus' in path:
        return mobile_card(sim, op, payload, state, user, national, session)
    if 'FacilityScore' in path or path.endswith('/GetRelationTypes'):
        return facility(sim, op, payload, state, user, national, session)
    if '/GiftCards' in path:
        return gift(sim, op, payload, state, user, national, session, tracking=tracking)
    if '/Cheque/' in path:
        return cheque(sim, op, payload, state, user, national, session)
    raise RuntimeError('Missing v2.1 simulator implementation')
