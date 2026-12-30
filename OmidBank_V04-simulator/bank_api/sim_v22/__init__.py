"""Part 4 synthetic workflows. No real investment, settlement or vehicle lookup."""
from ..contracts import OPERATIONS

def dispatch(sim,op,p,s,u,national,session):
    from .investment import dispatch as investment
    from .vehicles import dispatch as vehicles
    from .payment import dispatch as payment
    path=OPERATIONS[op]['path']
    if '/Investment/' in path:return investment(sim,op,p,s,u,national,session)
    if '/CarPlateNumber/' in path or '/Bill/' in path:return vehicles(sim,op,p,s,u,national,session)
    if op=='generate_payment_url':return payment(sim,op,p,s,u,national,session)
    raise RuntimeError('Missing Part 4 simulator implementation')
