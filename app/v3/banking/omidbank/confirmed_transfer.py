"""Remote own-account execution boundary; not an agent capability.
The workflow caller must have validated and consumed its confirmation challenge.
No local bank writes, and no retry of an uncertain mutation.
"""
from hashlib import sha256
from .identity import for_owner
from .financial_client import FinancialClient
from .dispatch import RemoteDispatch
from ...security.context import AccessDenied


def account_ref(customer_id, number):
    prefix = sha256(('m04:'+customer_id).encode()).hexdigest()[:16]
    return f'acct-{prefix}-'+sha256(str(number).encode()).hexdigest()[:24]


def own_payload(customer_id, plan, quote, deposits):
    if (plan.kind != 'TRANSFER' or plan.transfer_method != 'INTERNAL'
            or plan.destination_id or plan.destination_reference
            or plan.source_card_id or plan.destination_card_id):
        raise ValueError('UNSUPPORTED_REMOTE_PLAN')
    if plan.balance_condition:
        raise ValueError('REMOTE_CONDITION_REQUIRES_REVALIDATION')
    from ...workflows.domain import amount_in_rial
    amount = amount_in_rial(plan.amount, plan.unit, plan.scale)
    if (type(amount) is not int or amount <= 0 or quote.get('amount_rial') != amount
            or quote.get('target_type') != 'OWN_ACCOUNT' or quote.get('fee_rial') != 0
            or quote.get('total_debit_rial') != amount):
        raise ValueError('QUOTE_CHANGED')
    accounts = {account_ref(customer_id, a['depositNumber']): a for a in deposits}
    source = accounts.get(plan.source_account_id)
    target = accounts.get(plan.destination_account_id)
    if not source or not target or source == target:
        raise ValueError('INVALID_OWN_ACCOUNTS')
    if any(a['depositState'] != 'OPEN' for a in (source, target)):
        raise ValueError('ACCOUNT_INACTIVE')
    if source['depositTitle'] != quote.get('source_label') or target['depositTitle'] != quote.get('target_label'):
        raise ValueError('QUOTE_CHANGED')
    if source['availableBalance'] < amount:
        raise ValueError('INSUFFICIENT_FUNDS')
    return {'sourceAccount':source['depositNumber'], 'destinationAccount':target['depositNumber'],
            'sourceComment':'', 'destinationComment':'', 'reasonCode':'1', 'amount':amount}


async def execute_confirmed_own_transfer(repository, context, operation_id, plan, quote):
    context.require_access(context.scope, permissions=frozenset({'omidbank.confirm'}))
    if context.environment != 'MOCK' or repository.settings.banking_provider != 'omidbank':
        raise AccessDenied('ACCESS_DENIED')
    async with FinancialClient(repository.settings, for_owner(repository.settings, context.customer_id)) as client:
        deposits = (await client.call('get_customer_deposits'))['items']
        payload = own_payload(context.customer_id, plan, quote, deposits)
        return await RemoteDispatch(repository).execute(context, operation_id, 'transfer_to_own', payload, client)
