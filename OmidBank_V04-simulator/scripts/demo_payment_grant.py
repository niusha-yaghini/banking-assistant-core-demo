"""Issue a one-time LOCAL demo grant. Not a bank endpoint or a real payment token issuer."""
from __future__ import annotations
import argparse,json,secrets,time
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from standalone.server import settings
from bank_api.store import StateStore,digest
from bank_api.sim_v22.state import INVESTMENT_SERVICE,TOLL_SERVICE


def issue(store, owner, service, *, fund=None, plate=None, amount=None, ttl=600):
    if owner not in ('0000000001','0000000002') or type(ttl) is not int or not 60<=ttl<=3600:
        raise ValueError('Only the two synthetic identities; TTL 60..3600 seconds')
    with store.transaction() as s:
        user=s['users'].get(owner)
        if not user or not user['active']:raise ValueError('Synthetic customer not active')
        ext=s['v22'];raw='SIM-LOCAL-'+secrets.token_urlsafe(24)
        grant={'owner':owner,'expires':int(time.time())+ttl,'group':None,'result':None,'fixtureOnly':True}
        if service=='investment_issuance':
            if fund not in ext['funds'] or type(amount) is not int or amount<=0 or amount>=2**63 or plate is not None:
                raise ValueError('Choose an existing synthetic fund and positive integer IRR amount')
            f=ext['funds'][fund]; price=f['issuance']; setting=f['setting']
            from decimal import Decimal
            units=Decimal(amount)/Decimal(str(price))
            if not (setting['minIssuanceAsset']<=units<=setting['maxIssuanceAsset'] and units<=f['remainedUnit'] and amount<=setting['maxPayPerIssuanceRequest']):
                raise ValueError('Amount outside demo issuance limits')
            grant.update(serviceType=INVESTMENT_SERVICE,payId=fund,amount=amount)
        elif service=='freeway_toll':
            data=ext['toll_fixtures'].get(owner,{}).get(plate)
            if not data or data['LockedByPolice'] or not data['TotalBill'] or fund is not None or amount is not None:
                raise ValueError('Choose an owned synthetic, unlocked, positive toll fixture; amount is provider-bound')
            grant.update(serviceType=TOLL_SERVICE,payId=None,plateNumber=plate,amount=data['TotalBill'])
        else:raise ValueError('Unknown local service')
        ext['payment_grants'][digest(raw)]=grant
        return {'simulationOnly':True,'paymentToken':raw,'serviceType':grant['serviceType'],'payId':grant['payId'],
                'plateNumber':grant.get('plateNumber'),'amount':grant['amount'],'expiresAt':grant['expires']}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--user',required=True,choices=['demo1','demo2']);p.add_argument('--service',required=True,choices=['investment_issuance','freeway_toll']);p.add_argument('--fund');p.add_argument('--plate');p.add_argument('--amount',type=int);p.add_argument('--ttl',type=int,default=600);a=p.parse_args()
    cfg=settings()
    if cfg.payment_profile!='demo-explicit-service-map':p.error('Enable BANK_SIM_PAYMENT_PROFILE=demo-explicit-service-map explicitly for this simulator.')
    store=StateStore(cfg.database,cfg.fixture_file,cfg.demo_seed_profile)
    print(json.dumps(issue(store,'000000000'+a.user[-1],a.service,fund=a.fund,plate=a.plate,amount=a.amount,ttl=a.ttl),ensure_ascii=False))

if __name__=='__main__':main()
