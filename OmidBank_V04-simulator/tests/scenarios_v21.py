"""Assertion-bearing all-72 DOCX workflow, reusable over encrypted HTTP.
All amounts, prices, identifiers and endpoint-gap interpretations are synthetic.
"""
from bank_api.contracts import OPERATIONS
from scenarios import N, M, PAN, OTP, demo_password
N2 = '0000000002'
M2 = '09000000002'
SAYAD = 'SIM-1-0001'
NEW = {n for n, o in OPERATIONS.items() if o.get('introduced_in') == '2.1.0'}


def login_as(call, number=1):
    national = str(number).zfill(10)
    call('get_token', {'nationalCode': national, 'mobileNumber': f'0900000000{number}'})
    username = f'demo{number}'
    call('login_um', {'userName': username, 'password': demo_password(username)})


def balance(call):
    return call('get_customer_deposits', {})['items'][0]['balance']


def gift_issue_args(**card_updates):
    return {'cardInformation': {'sourceDepositNumber': 'D1001', 'pan': PAN, 'amount': 500000,
                               'packagingId': 1, 'designId': 1, 'textId': 1, **card_updates},
            'receiver': {'nationalCode': N2, 'phoneNumber': M2}}


def gift_start(call):
    request = call('issue_gift_card', gift_issue_args())
    entries = call('get_gift_cards', {'step': 1, 'donated': True, 'pageSize': 20, 'pageNumber': 0})['items']
    entry = next(r for r in entries if r['requestId'] == request['requestId'])
    return {'requestId': request['requestId'], 'id': entry['id'], 'tracker': request['tracker'], 'otp': OTP}


def cheque_update_args(rid, sayad=SAYAD, serial='1'):
    return {'requestId': rid, 'amount': 12345, 'description': 'Synthetic only', 'reasonCode': 'DEMO',
            'dueDate': 2000000000, 'depositNumber': 'D1001', 'serialNumber': serial,
            'receivers': [{'name': 'Demo User 2', 'nationalId': N2, 'personalityType': 0}]}


def issue_cheque(call, sayad=SAYAD, serial='1'):
    rid = call('init_issue_sayad_cheque', {'sayadId': sayad})['requestId']
    call('update_issue_sayad_cheque', cheque_update_args(rid, sayad, serial))
    assert call('get_issue_sayad_cheque', {'requestId': rid})['amount'] == 12345
    args = {'requestId': rid, 'reminder': True}
    assert call('issue_sayad_cheque', args) == {}
    assert call('issue_sayad_cheque', args) == {}
    return rid


def run_new(call):
    login_as(call)
    assert call('get_mobile_transfer', {'mobileNumber': M}) is None
    assert 'SYNTHETIC' in call('get_mobile_transfer_agreements', {})
    call('change_mobile_transfer_active_state', {'active': True, 'depositNumber': 'D1001'})
    result = call('get_mobile_transfer', {'mobileNumber': M})
    assert result['isActive'] and result['depostInfo']['depositNumber'] == 'D1001'
    call('change_mobile_transfer_deposit_number', {'depositNumber': 'D1002'})
    assert call('get_mobile_transfer', {'mobileNumber': M})['depositNumber'] == 'D1002'
    call('send_card_status_otp', {'mobileNumber': M})
    call('verify_card_status_otp', {'status': False, 'otp': OTP, 'pan': PAN})
    assert call('get_my_cards', {'nationalCode': N})['items'][0]['state'] == 0
    call('send_card_status_otp', {'mobileNumber': M})
    call('verify_card_status_otp', {'status': 1, 'otp': OTP, 'pan': PAN})
    assert call('get_my_cards', {'nationalCode': N})['items'][0]['state'] == 1
    assert call('get_facility_score_summary', {})['totalScore'] == 20000
    assert call('get_facility_score', {})['items'][0]['mainScore'] == 10000
    assert call('get_facility_relation_types', {})['items'][0]['code'] == 'DEMO'
    q = call('inquiry_facility_score', {'sourceAccountNumber': 'D1001', 'destinationNationalCode': N2,
             'destinationAccountNumber': 'D2001', 'mainScore': 10000, 'transferScore': 100,
             'depositType': None, 'relationTypeCode': None, 'description': 'Synthetic only'})
    ref = q['refrenceCode']
    call('send_facility_score_otp', {'refrenceCode': ref})
    paid = call('verify_facility_score_otp', {'refrenceCode': ref, 'otpCode': OTP})
    assert paid == call('verify_facility_score_otp', {'refrenceCode': ref, 'otpCode': OTP})
    assert call('get_facility_score_summary', {})['totalScore'] == 19900
    assert 'SYNTHETIC' in call('get_gift_card_agreements', {})
    assert 'SYNTHETIC' in call('get_gift_card_introduction', {})
    assert call('get_gift_card_design_availability', {}) is None
    assert call('get_gift_card_tags', {})['items'][0]['id'] == 1
    assert call('get_gift_card_designs', {'tagId': 1})['items'][0]['isAvailable']
    assert call('get_gift_card_texts', {'tagId': 1})['items'][0]['text']
    assert call('get_gift_card_packages', {})['items'][0]['price'] == 1000
    assert call('get_gift_card_package_detail', {'id': 1})['isAvailable']
    assert call('get_gift_card_charges', {})['items'][0]['amount'] == 500000
    assert call('inquiry_gift_card_financial', {})['isEligible']
    postal = call('inquiry_gift_card_postal_code', {'postalCode': '0000000001'})
    assert postal['address']
    assert call('get_gift_card_user_information', {})['nationalCode'] == N
    call('update_gift_card_order_preview', {'orderPreview': {
        'card': {'sourceDepositNumber': 'D1001', 'amount': 500000, 'packagingId': 1},
        'receiver': {**postal, 'postalCode': '0000000001'}}})
    preview = call('get_gift_card_order_preview', {'requestId': 0})
    assert preview['card']['totalPayment'] == 514000
    before = balance(call)
    args = gift_start(call)
    assert balance(call) == before  # Reservation/OTP must not debit yet.
    assert call('get_gift_card_order_preview', {'requestId': args['requestId']})['card']['totalPayment'] == 514000
    assert call('get_gift_card_detail', {'requestId': args['requestId'], 'id': args['id']})['card']
    result = call('verify_gift_card_payment_otp', args)
    assert result['currentStatus'] == 2 and result['pan']
    assert result == call('verify_gift_card_payment_otp', args)
    assert balance(call) == before - 514000
    assert len(call('get_cheque_menu', {'depositNumber': 'D1001'})['items']) == 6
    books = call('inquiry_cheque_book_list', {'depositNumber': 'D1001'})['items']
    assert any(r['number'] == 10001 for r in books)
    leaves = call('inquiry_cheque', {'depositNumber': 'D1001', 'chequeBookNumber': '10001'})['items']
    assert any(r['sayadId'] == SAYAD for r in leaves)
    assert call('inquiry_sayad_cheque_by_issuer', {'sayadId': SAYAD})['sayadId'] == SAYAD
    assert call('inquiry_sayad_cheque_by_issuer_with_holder', {'sayadId': SAYAD})['sayadId'] == SAYAD
    assert call('inquiry_sayad_receiver_name', {'nationalId': N2, 'sayadId': SAYAD})['items'][0]['name'] == 'Demo User 2'
    issue_cheque(call)
    assert call('get_selected_cheque_recipients', {})['items'][0]['nationalId'] == N2
    call('remove_selected_cheque_recipient', {'nationalId': N2})
    assert call('get_selected_cheque_recipients', {})['items'] == []
    call('set_cheque_reminder', {'enable': True, 'dueDate': 2000000000, 'sayadId': SAYAD, 'description': 'Local reminder only'})
    login_as(call, 2)
    assert call('get_facility_score_summary', {})['totalScore'] == 20100
    incoming = call('get_gift_cards', {'step': 2, 'donated': False, 'pageSize': 20, 'pageNumber': 0})['items']
    assert any(r['requestId'] == args['requestId'] for r in incoming)
    detail = call('get_gift_card_detail', {'requestId': args['requestId'], 'id': args['id']})
    assert detail['card']['sourceDepositNumber'] is None
    assert call('inquiry_sayad_cheque_by_holder', {'sayadId': SAYAD})['allowedAcceptActionType'] == 0
    call('accept_or_reject_sayad_cheque', {'sayadId': SAYAD, 'accept': True})
    assert call('inquiry_sayad_cheque_by_transfer', {'sayadId': SAYAD})['allowedAcceptActionType'] == 0
    assert call('inquiry_sayad_cheque_by_giveback', {'sayadId': SAYAD})['allowedAcceptActionType'] == 0
    assert call('give_back_sayad_cheque', {'sayadId': SAYAD, 'description': 'Synthetic return'})['result'] == 0
    login_as(call)
    # Explicit pre-bound synthetic context ONLY: the bank documents omit its creation endpoint.
    call('inquiry_sayad_cheque_by_transfer', {'sayadId': 'SIM-TRANSFERABLE-1'})
    transferred = call('transfer_sayad_cheque', {'requestId': 'SIM-XFER-1'})
    assert transferred['result'] == 1
    assert transferred == call('transfer_sayad_cheque', {'requestId': 'SIM-XFER-1'})
    for name in sorted(NEW):
        if name.startswith('get_webview_'):
            url = call(name, {})['url']
            assert url.startswith('https://webview.example.invalid/simulator/')
