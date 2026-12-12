"""Read-only receipt retrieval for a scoped, acknowledged dispatch.
An unknown dispatch without a bank transaction ID cannot be reconciled here.
"""
from .financial_client import FinancialClient
from .identity import for_owner
from ...security.context import AccessDenied
from ...storage.ports import NotFound

async def lookup_receipt(repository, context, operation_id):
    context.require_access(context.scope, permissions=frozenset({'omidbank.confirm'}))
    if context.environment != 'MOCK' or repository.settings.banking_provider != 'omidbank':
        raise AccessDenied('ACCESS_DENIED')
    async with repository.connection() as conn:
        row = await (await conn.execute('''SELECT status,transaction_id FROM niusha_v3.remote_dispatch
            WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s''',
            (context.customer_id,context.conversation_id,operation_id))).fetchone()
    if not row:
        raise NotFound('NOT_FOUND')
    if row['status'] != 'ACKNOWLEDGED' or not row['transaction_id']:
        return {'status':'UNRESOLVED','receipt':None}
    try:
        tid = int(row['transaction_id'])
        if not 0 < tid < 2**63:
            raise ValueError()
    except (ValueError,TypeError):
        return {'status':'UNRESOLVED','receipt':None}
    async with FinancialClient(repository.settings, for_owner(repository.settings,context.customer_id)) as client:
        data = await client.financial_call('get_transaction_detail',{'transactionId':tid})
    return {'status':'RECEIPT_RETRIEVED','receipt':data}
