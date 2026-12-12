"""Deterministic M05 read-only extension of the stored immutable M04 seed.

No existing rows or balances are rewritten. Legacy transaction reads retain the
original twelve-row latest sample; semantic reads add older synthetic samples.
All supplemental records are versioned derived MOCK data, not financial writes.
"""
from calendar import monthrange
from datetime import date, timedelta
from hashlib import sha256
from ..banking.contracts import validate_result
from ..storage.ports import StorageUnavailable
from .catalog import CATALOG, valid_value


def subtract_months(day: date, months: int) -> date:
    year, month = divmod(day.year*12+day.month-1-months,12)
    return date(year,month+1,min(day.day,monthrange(year,month+1)[1]))


def semantic_view(snapshot, customer_id, *, metadata=None):
    try:
        metadata = metadata or {}
        if not isinstance(metadata,dict) or set(metadata)-{'destinations','payment_dates','transaction_categories','financial_enabled','generation','bank_revision','remote','unavailable','available_balances','unavailable_loans','loan_summaries','limits','loan_accounts','card_expiry','positions'}:
            raise ValueError('Invalid workflow metadata')
        data={e:validate_result(e,r) for e,r in snapshot.items()}
        if set(data)!={'customer','accounts','cards','transactions','loans','installments'}:
            raise ValueError('Snapshot entities')
        dates={r['as_of'] for r in data.values()}
        if len(dates)!=1: raise ValueError('Snapshot date mismatch')
        day=date.fromisoformat(dates.pop())
        rows={e:[dict(row) for row in r['items']] for e,r in data.items()}
        prefix=sha256(('m04:'+customer_id).encode()).hexdigest()[:16]
        def ref(kind,suffix): return f'{kind}-{prefix}-{suffix}'
        # Never accept a foreign base snapshot from an adapter.
        for e,kind in [('accounts','acct'),('cards','card'),('transactions','txn'),('loans','loan'),('installments','inst')]:
            key=CATALOG[e].key
            if any(not r[key].startswith(f'{kind}-{prefix}-') for r in rows[e]):
                raise ValueError('Foreign fixture')
        if any((r['source']=='omidbank-simulator-v1') != bool(metadata.get('remote')) for r in data.values()):
            raise ValueError('Provider mismatch')
        if metadata.get('remote'):
            rows['balances']=[{'account_id':a['account_id'],'alias':a['alias'],
                'ledger_balance_rial':a['balance_rial'],'ledger_balance_toman':a['balance_toman'],
                'available_balance_rial':metadata['available_balances'][a['account_id']],
                'available_balance_toman':metadata['available_balances'][a['account_id']]//10} for a in rows['accounts']]
            for r in rows['transactions']: r['category']=metadata['transaction_categories'][r['transaction_id']]
            for e in ('recipients','destinations','banking_policies'): rows[e]=[]
            dates=metadata.get('payment_dates',{})
            rows['payment_records']=[{
                'payment_id':ref('payment',i['installment_id'].rsplit('-',1)[-1]),
                'installment_id':i['installment_id'],'amount_rial':i['amount_rial'],
                'amount_toman':i['amount_toman'],'paid_date':dates[i['installment_id']],'status':'PAID'}
                for i in rows['installments'] if i['status']=='PAID' and i['installment_id'] in dates]
            methods={}
            for items in metadata.get('limits',{}).values():
                for item in items:
                    if item.get('transferTitle'):
                        methods[item['transferType']]=item['transferTitle']
            rows['transfer_methods']=[{'method_id':ref('method',k),'alias':title,
                'execution_enabled':bool(metadata.get('financial_enabled') and k in (1,2,3,4,6,7))}
                for k,title in sorted(methods.items())]
            return day,rows
        rows['balances']=[{'account_id':a['account_id'],'alias':a['alias'],
            **{f'{kind}_balance_{unit}':a['balance_'+unit] for kind in ('ledger','available') for unit in ('rial','toman')}}
            for a in rows['accounts']]
        categories={'CREDIT':('SALARY','DEPOSIT','TRANSFER'),'DEBIT':('PURCHASE','BILL','TRANSFER')}
        actual_categories=metadata.get('transaction_categories',{})
        if not isinstance(actual_categories,dict) or not set(actual_categories)<={r['transaction_id'] for r in rows['transactions']}:
            raise ValueError('Invalid transaction category metadata')
        for i,r in enumerate(rows['transactions']):
            suffix=r['transaction_id'].rsplit('-',1)[-1]
            # Preserve original seed category even after actual MOCK entries are prepended.
            seed_index=ord(suffix)-ord('a') if len(suffix)==1 and 'a'<=suffix<='l' else i
            if suffix.startswith('v5_'):
                seed_index=int(suffix.rsplit('_',1)[-1])
            r['category']=actual_categories.get(r['transaction_id'],categories[r['direction']][seed_index%3])
        # Fill older days of the approved three-calendar-month window. The
        # first twelve rows, amounts, dates and IDs remain exactly M04 data.
        oldest=min((date.fromisoformat(r['date']) for r in rows['transactions']),default=day)
        days=(day-subtract_months(day,3)).days
        for offset in range((day-oldest).days+1,days+1):
            if not rows['accounts']: break
            amount=(65_000+offset*7_910)*10
            direction='CREDIT' if offset%4==0 else 'DEBIT'
            rows['transactions'].append({'transaction_id':ref('txn',f'older{offset}'),
                'account_id':rows['accounts'][offset%len(rows['accounts'])]['account_id'],
                'date':(day-timedelta(days=offset)).isoformat(),'direction':direction,
                'amount_rial':amount,'amount_toman':amount//10,'category':categories[direction][offset%3]})
        rows['recipients']=[{'recipient_id':ref('recipient','sample-a'),'alias':'گیرنده آزمایشی الف'},
                            {'recipient_id':ref('recipient','sample-b'),'alias':'گیرنده آزمایشی ب'}]
        rows['destinations']=[{'destination_id':ref('destination',f'sample-{i}'),'recipient_id':r['recipient_id'],
            'alias':'مقصد آزمایشی '+('الف' if i==0 else 'ب'),'kind':('SYNTHETIC_ACCOUNT' if i==0 else 'SYNTHETIC_CARD'),
            'masked_reference':f'SYN-****-{i+11:02d}'} for i,r in enumerate(rows['recipients'])]
        # Extended demo directory; old fixture generation remains unchanged.
        if any(r['installment_id'].rsplit('-',1)[-1].startswith(('mv2','hv2','mv3','hv3','mv4','hv4')) for r in rows['installments']):
            names=('علی رضایی','علی محمدی','مریم احمدی','سارا حسینی','رضا کریمی','محمد نادری','نگار موسوی','حامد جعفری')
            for i,name in enumerate(names):
                rid=ref('recipient',f'demo-{i}'); rows['recipients'].append({'recipient_id':rid,'alias':name})
                rows['destinations'].append({'destination_id':ref('destination',f'demo-{i}'),'recipient_id':rid,'alias':name,
                    'kind':'SYNTHETIC_CARD','masked_reference':f'SYN-****-{i+21:02d}'})
        registered=metadata.get('destinations',[])
        if not isinstance(registered,list) or len(registered)>100: raise ValueError('Destination budget')
        for item in registered:
            if (not isinstance(item,dict) or not item['destination_id'].startswith(f'destination-{prefix}-reg-')
                    or not item['recipient_id'].startswith(f'recipient-{prefix}-reg-')): raise ValueError('Foreign destination')
            rows['destinations'].append(dict(item))
            rows['recipients'].append({'recipient_id':item['recipient_id'],'alias':item['alias']})
        enabled=metadata.get('financial_enabled',False)
        rows['transfer_methods']=[{'method_id':ref('method',k),'alias':a,'execution_enabled':bool(enabled and (k in ('internal','card') or (k=='interbank' and any(r['installment_id'].rsplit('-',1)[-1].startswith(('mv2','hv2','mv3','hv3','mv4','hv4')) for r in rows['installments']))))}
            for k,a in [('internal','انتقال داخلی'),('card','کارت به کارت'),('interbank','انتقال بین بانکی')]]
        rows['banking_policies']=[{'policy_id':ref('policy','read-only'),'alias':'سیاست محیط آزمایشی',
            'description':('فقط عملیات ساختگی با تأیید صریح و اعتبارسنجی مستقل مجاز است.' if enabled else 'فقط استعلام داده ساختگی مجاز است؛ عملیات مالی فعال نیست.')}]
        rows['payment_records']=[{'payment_id':ref('payment',f'paid-{i}'),'installment_id':r['installment_id'],
            'amount_rial':r['amount_rial'],'amount_toman':r['amount_toman'],'paid_date':metadata.get('payment_dates',{}).get(r['installment_id'],r['due_date']),'status':'PAID'}
            for i,r in enumerate(rows['installments']) if r['status']=='PAID']
        for name,spec in CATALOG.items():
            records=rows[name]
            if len(records)>1000: raise ValueError('Fixture budget')
            keys=set()
            for row in records:
                if set(row)!=set(spec.fields) or any(not valid_value(spec.fields[f],v) for f,v in row.items()):
                    raise ValueError('Invalid fixture row')
                if spec.key:
                    if row[spec.key] in keys: raise ValueError('Duplicate fixture key')
                    keys.add(row[spec.key])
                for f in spec.fields:
                    if f.endswith('_rial') and f[:-5]+'_toman' in row and row[f]!=row[f[:-5]+'_toman']*10:
                        raise ValueError('Inconsistent currency')
            for relation in spec.relations.values():
                targets={r[relation.remote_key] for r in rows[relation.target]}
                if any(r[relation.local_key] not in targets for r in records): raise ValueError('Broken fixture relation')
        return day,rows
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        raise StorageUnavailable('MOCK_BANK_SNAPSHOT_INVALID') from None
