"""Shared financial limits, owner-scoped directory and condition evaluation."""
import json
from hashlib import sha256
from operator import gt, ge, eq, ne, lt, le

from ..security.context import AccessDenied
from ..queries.fixture_view import semantic_view
from ..queries.catalog import CATALOG, field_spec
from ..queries.contracts import Predicate, predicates
from ..queries.predicates import _matches
from .contracts import CatalogCondition


POLICY_VERSION = 'm11-mock-v1'
PERMISSION = frozenset({'mock_banking.read','mock_banking.prepare','conversation.write'})
CONFIRM_PERMISSION = PERMISSION | {'mock_banking.confirm'}
TERMINAL = frozenset({'SUCCEEDED','FAILED','CANCELLED','EXPIRED','INVALIDATED','PARTIAL','FAILED_BATCH'})
PENDING = frozenset({'WAITING_INPUT','AWAITING_CONFIRMATION'})
MAX_AMOUNT_RIAL = 10**12
MAX_DESTINATIONS = 100

class Rejected(ValueError):
    """Safe enumerated business rejection; no effect has occurred."""

def canonical(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()

def digest(value):
    return sha256(canonical(value)).hexdigest()

def authorize(context, *, confirm=False):
    context.require_access(context.scope,permissions=CONFIRM_PERMISSION if confirm else PERMISSION)
    if context.environment!='MOCK': raise AccessDenied('ACCESS_DENIED')

def find(rows, key, identity):
    if identity is None: return None
    match=next((r for r in rows if r[key]==identity),None)
    if match is None: raise AccessDenied('ACCESS_DENIED')
    return match

def prefix_for(customer_id):
    return sha256(('m04:'+customer_id).encode()).hexdigest()[:16]

def directory(snapshot, metadata, customer_id):
    _, rows=semantic_view(snapshot,customer_id,metadata=metadata)
    if metadata.get('remote'):
        # Funding choices, reserves and shortfalls use withdrawable balances.
        balances=metadata['available_balances']
        rows['accounts']=[{**a,'balance_rial':balances[a['account_id']],
                           'balance_toman':balances[a['account_id']]//10} for a in rows['accounts']]
    return {k:rows[k] for k in ('accounts','cards','installments','loans','destinations','transfer_methods')}

OPS={'GT':gt,'GTE':ge,'EQ':eq,'NE':ne,'LT':lt,'LTE':le}


def condition_view(condition, snapshot, metadata, owner):
    if condition is None: return None
    if isinstance(condition,CatalogCondition):
        _,rows=semantic_view(snapshot,owner,metadata=metadata)
        # Validate every ID before evaluating AND/OR/NOT_EXISTS. Missing or
        # foreign IDs are access failures, never proof of a negative condition.
        def display_operand(spec,value):
            if spec.kind!='id' or value is None: return value
            target=CATALOG[spec.target]
            record=find(rows[spec.target],target.key,value)
            if 'alias' in record: return record['alias']
            if spec.target=='installments':
                loan=find(rows['loans'],'loan_id',record['loan_id'])
                return f"{loan['alias']} / {record['due_date']}"
            raise AccessDenied('ACCESS_DENIED')
        for p in predicates(condition.filter):
            spec=field_spec(condition.entity,p.field)
            for v in p.value if isinstance(p.value,list) else [p.value]: display_operand(spec,v)
        def display(node):
            if not isinstance(node,Predicate): return {'op':node.op,'children':[display(c) for c in node.children]}
            spec=field_spec(condition.entity,node.field)
            val=[display_operand(spec,v) for v in node.value] if isinstance(node.value,list) else display_operand(spec,node.value)
            return {'field':node.field,'label':spec.label,'op':node.op,'value':val,'unit':spec.unit}
        count=sum(_matches(r,condition.filter) for r in rows[condition.entity])
        return {'type':'CATALOG','entity':condition.entity,'quantifier':condition.quantifier,
                'filter':display(condition.filter),'match_count':count,
                'matched':bool(count) if condition.quantifier=='EXISTS' else not count}
    row=find(directory(snapshot,metadata,owner)['accounts'],'account_id',condition.account_id)
    return {'account_label':row['alias'],'op':condition.op,'amount_rial':condition.amount_rial,
            'observed_rial':row['balance_rial'],'matched':OPS[condition.op](row['balance_rial'],condition.amount_rial)}
