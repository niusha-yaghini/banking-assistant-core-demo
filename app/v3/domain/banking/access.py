"""Scope checks and selection of approved entities in a validated snapshot."""
from ..security.context import AccessDenied
from .contracts import validate_result

PERMISSION = frozenset({'mock_banking.read'})
ENTITIES = ('customer','accounts','cards','transactions','loans','installments')


def authorize(context):
    context.require_access(context.scope, permissions=PERMISSION)
    if context.environment!='MOCK':
        raise AccessDenied('ACCESS_DENIED')


def select_entity(context,snapshot,entity,*,account_id=None,loan_id=None):
    authorize(context)
    if entity not in ENTITIES:
        raise AccessDenied('ACCESS_DENIED')
    if (account_id is not None and entity!='transactions') or (loan_id is not None and entity!='installments'):
        raise ValueError('INVALID_FILTER')
    if account_id is not None and account_id not in {a['account_id'] for a in snapshot['accounts']['items']}:
        raise AccessDenied('ACCESS_DENIED')
    if loan_id is not None and loan_id not in {a['loan_id'] for a in snapshot['loans']['items']}:
        raise AccessDenied('ACCESS_DENIED')
    result=snapshot[entity]
    rows=[r for r in result['items'] if (account_id is None or r.get('account_id')==account_id)
         and (loan_id is None or r.get('loan_id')==loan_id)]
    return validate_result(entity,{**result,'items':rows,'count':len(rows),'status':'SUCCESS' if rows else 'EMPTY'})
