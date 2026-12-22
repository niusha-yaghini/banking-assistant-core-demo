"""Translate a scoped, approved transfer into the simulator's rail-specific steps."""
from app.v3.domain.financial.domain import Rejected

RAILS = {'OWN': 1, 'INTERNAL': 2, 'SATNA': 3, 'PAYA': 4, 'CARD_TO_CARD': 6, 'POL': 7}


def endpoints(plan, bank):
    private = bank['private']
    source = private['accounts'][plan.source_account_id]
    target = private['accounts'].get(plan.destination_account_id)
    if source['depositState'] != 'OPEN' or target and target['depositState'] != 'OPEN':
        raise Rejected('ACCOUNT_INACTIVE')
    if plan.transfer_method == 'CARD_TO_CARD':
        src = private['cards'][plan.source_card_id]['cardNumber']
        dest = private['cards'][plan.destination_card_id]['cardNumber'] if target else bank['destination']
        return src, dest
    if plan.transfer_method == 'INTERBANK':
        return source['depositNumber'], target['depositIban'] if target else bank['destination']
    return source['depositNumber'], target['depositNumber'] if target else bank['destination']


async def transfer_quote(client, plan, q, bank, *, reserved=False):
    rail = plan.rail if plan.transfer_method == 'INTERBANK' else plan.transfer_method
    if rail in (None, 'INTERNAL') and plan.destination_account_id:
        rail = 'OWN'
    if rail not in RAILS:
        raise Rejected('DESTINATION_METHOD_MISMATCH')
    source = bank['private']['accounts'][plan.source_account_id]
    _, destination = endpoints(plan, bank)
    amount = q['amount_rial']
    limits = bank['workflow_data']['limits'][plan.source_account_id]
    matching = [item for item in limits if item['transferType'] == RAILS[rail]]
    if len(matching) != 1 or any(type(matching[0].get(key)) is not int for key in
            ('minTransfer','maxTransfer','transferLimitToday','transferLimitMonthly')):
        raise Rejected('TRANSFER_LIMIT')
    limit = matching[0]
    if not limit['minTransfer'] <= amount <= limit['maxTransfer'] or (
            not reserved and amount > min(limit['transferLimitToday'], limit['transferLimitMonthly'])):
        raise Rejected('TRANSFER_LIMIT')
    inquiry = await client.financial_call('validate_smart_transfer', {
        'sourceDepositNumber': source['depositNumber'], 'destinationNumber': destination, 'amount': amount})
    methods = [m for m in inquiry['items'] if m['transferType'] == RAILS[rail]]
    if len(methods) != 1:
        raise Rejected('DESTINATION_METHOD_MISMATCH')
    method = methods[0]
    fee = method['wage']
    if type(fee) is not int or fee < 0 or source['availableBalance'] < amount + fee:
        raise Rejected('INSUFFICIENT_FUNDS')
    # A pending OTP may already reserve the daily quota. Final approval in
    # the same session rechecks it excluding exactly that reservation.
    if method['isActive'] is not True and not (reserved and method.get('errorMessage') in (
            'DAILY_REMAINING_EXCEEDED', 'MONTHLY_REMAINING_EXCEEDED', 'DESTINATION_INCOMING_COUNT_LIMIT')):
        raise Rejected('TRANSFER_LIMIT')
    if bool(plan.destination_account_id) != inquiry['mySelf']:
        raise Rejected('DESTINATION_OWNERSHIP_CHANGED')
    if rail in ('OWN','INTERNAL') and inquiry['receiverDepositNumber'] != destination:
        raise Rejected('DESTINATION_METHOD_MISMATCH')
    if rail == 'CARD_TO_CARD' and inquiry['receiverCardNumber'] != destination:
        raise Rejected('DESTINATION_METHOD_MISMATCH')
    if rail in ('POL', 'SATNA', 'PAYA') and inquiry['receiverIbanNumber'] != destination:
        raise Rejected('DESTINATION_METHOD_MISMATCH')
    name = inquiry['destinationCardInfo']
    if not name or len(name) > 80:
        raise Rejected('UNVERIFIED_DESTINATION')
    from app.v3.domain.security.synthetic_text import safe_text
    if not safe_text(name):
        raise Rejected('UNVERIFIED_DESTINATION')
    return {**q, 'rail': rail, 'fee_rial': fee, 'total_debit_rial': amount + fee,
            'beneficiary': name, 'destination_mask': '****' + destination[-4:],
            'reason_code': '1', 'description': plan.description or '',
            'otp_required': rail != 'OWN'}, inquiry


async def request_otp(client, plan, q, bank, inquiry):
    src, dest = endpoints(plan, bank)
    rail, amount, description = q['rail'], q['amount_rial'], q['description']
    call = client.financial_call
    if rail == 'CARD_TO_CARD':
        pair = {'nationalCode': client.identity['national_code'], 'pan': src, 'destinationPan': dest}
        detail = await call('inquiry_destination_card', pair)
        if detail['destinationCardInfo'] != q['beneficiary'] or not detail['referenceNumber']:
            raise Rejected('UNVERIFIED_DESTINATION')
        token = await call('get_withdraw_payment_token', {'nationalCode': pair['nationalCode'],
                           'code': detail['referenceNumber'], 'serviceId': 7, 'amount': amount})
        if token['amount'] != amount or token['serviceId'] != 7 or not token['transactionToken']:
            raise Rejected('PAYMENT_TOKEN_INVALID')
        await call('send_harim_otp', {**pair, 'amount': amount, 'otpActionType': 46,
                                      'cardAcceptorName': 'LOCAL BANK SIMULATOR'})
        return 'card_transfer', {**pair, 'amount': amount, 'transactionToken': token['transactionToken'],
                'referenceNumber': detail['referenceNumber'], 'serviceId': 7,
                'saveDestinationCard': False, 'description': description}
    if rail == 'INTERNAL':
        request = {'destinationDescription': description, 'sourceDescription': description,
                   'destinationDepositNumber': dest, 'sourceDepositNumber': src, 'amount': amount}
        step = await call('transfer_to_other_step1', request)
        if (any(step[k] != v for k, v in request.items()) or not step['transactionTransferId']
                or step['recieverName'] != inquiry['receiverFirstName']
                or step['recieverLastName'] != inquiry['receiverLastName']):
            raise Rejected('UNVERIFIED_DESTINATION')
        response = await call('transfer_to_other_step2', {'transactionTransferId': step['transactionTransferId']})
        operation = 'transfer_to_other_step3'
    elif rail in ('POL', 'PAYA', 'SATNA'):
        first, last = ('receiverName', 'receiverLastName') if rail == 'POL' else ('recieverName', 'recieverlastName')
        response = await call(rail.lower(), {'sourceDepNum': src, 'destinationDepNum': dest,
            first: inquiry['receiverFirstName'], last: inquiry['receiverLastName'],
            'description': description, 'transactionBillNumber': '', 'detailType': '1', 'amount': amount})
        operation = 'approve_' + rail.lower()
    else:
        raise Rejected('OTP_NOT_REQUIRED')
    if not response['tracker']:
        raise Rejected('OTP_UNAVAILABLE')
    return operation, {'tracker': response['tracker'], 'reasonCode': q['reason_code']}


def final_payload(plan, q, bank, body, grant):
    if q['otp_required']:
        if not grant or not body.otp:
            raise Rejected('OTP_REQUIRED')
        operation, payload = grant
        if operation == 'card_transfer':
            if not all((body.cvv2, body.expire_year, body.expire_month)):
                raise Rejected('CARD_DETAILS_REQUIRED')
            return operation, {**payload, 'pin': body.otp, 'cvv2': body.cvv2,
                               'expireYear': body.expire_year, 'expireMonth': body.expire_month}, None
        return operation, {**payload, 'otp': body.otp}, None
    if body.otp or body.cvv2 or body.expire_year or body.expire_month:
        raise Rejected('UNEXPECTED_CREDENTIALS')
    if plan.kind == 'PAY_INSTALLMENT':
        guard = bank['private']['guards'][plan.installment_id]
        if guard['amount_irr'] != q['amount_rial']:
            raise Rejected('INSTALLMENT_CHANGED')
        return 'pay_installment', {'loanNumber': guard['loan_number'],
            'depositNumber': bank['private']['accounts'][plan.source_account_id]['depositNumber'],
            'amount': q['amount_rial'], 'isOtherInstallment': False, 'saveLoanNumber': False,
            'additionalDescription': ''}, guard
    if q['rail'] != 'OWN':
        raise Rejected('OTP_REQUIRED')
    src, dest = endpoints(plan, bank)
    return 'transfer_to_own', {'sourceAccount': src, 'destinationAccount': dest,
        'sourceComment': q['description'], 'destinationComment': q['description'],
        'reasonCode': q['reason_code'], 'amount': q['amount_rial']}, None
