"""Gift-card lifecycle on synthetic fixtures only; no issuance, SMS or delivery service.

Prices, tags, images, identifier allocation and step/status semantics are local demo
policies. Bank response schemas with unknown data remain unconstrained in the registry.
"""
from __future__ import annotations

import copy
import json
from ..contracts import OPERATIONS, ContractError, default_value, validate
from ..errors import BankError, denied
from ..simulator import amount, now, paged, require, token
from ..store import digest

PACKAGES = [{'id': 1, 'title': 'پاکت ساده سپه', 'imageUrl': 'https://images.example.invalid/package-1',
             'price': 1_000, 'gallery': ['https://images.example.invalid/package-1'],
             'isPopular': True, 'isAvailable': True}]
DESIGNS = [{'id': 1, 'imageUrl': 'https://images.example.invalid/design-1', 'isPopular': True, 'isAvailable': True}]
TEXTS = [{'id': 1, 'text': 'تقدیم با مهر و آرزوی روزهایی روشن'}]
CHARGES = [{'id': 1, 'amount': 500_000}, {'id': 2, 'amount': 1_000_000}]
TAGS = [{'id': i, 'label': label} for i,label in enumerate(('عمومی','تولد','ازدواج','تشکر','نوروز','مناسبت سازمانی'),1)]
for i in range(2,7):
    DESIGNS.append({'id': i, 'imageUrl': f'https://images.example.invalid/design-{i}', 'isPopular': i in (2,3), 'isAvailable': i != 6})
    TEXTS.append({'id': i, 'text': ('تولدت مبارک','پیوندتان مبارک','با سپاس فراوان','سال نو مبارک','با بهترین آرزوها')[i-2]})
PACKAGES.extend({'id':i,'title':title,'imageUrl':f'https://images.example.invalid/package-{i}', 'price':price,
                 'gallery':[f'https://images.example.invalid/package-{i}',f'https://images.example.invalid/package-{i}-back'],
                 'isPopular':i==2,'isAvailable':i!=4} for i,title,price in ((2,'پاکت طرح ترنج',20000),(3,'جعبه هدیه سرمه‌ای',45000),(4,'جعبه ویژه یادگار',60000)))
CHARGES.extend({'id':i,'amount':value} for i,value in enumerate((2_000_000,5_000_000,10_000_000,20_000_000,50_000_000),3))
# Additional synthetic options; existing IDs and prices are preserved for saved orders.
TAGS.extend([{'id':7,'label':'روز مادر و پدر'},{'id':8,'label':'فارغ‌التحصیلی'}])
DESIGNS.extend([{'id':i,'imageUrl':f'https://images.example.invalid/design-{i}','isPopular':i==7,'isAvailable':True} for i in (7,8)])
TEXTS.extend([{'id':7,'text':'به پاس همه مهربانی‌هایت'},{'id':8,'text':'برای موفقیت‌های تازه‌ات'}])
WAGE = 10_000
TAX = 1_000
DELIVERY_PRICE = 2_000


def integer_id(value, *, zero=False):
    require(not isinstance(value, bool) and isinstance(value, (int, float)) and
            value == int(value) and (value >= 0 if zero else value > 0) and value < 2**63,
            'شناسه عدد صحیح نامعتبر است')
    return str(int(value))


def preview(card, receiver):
    schema = OPERATIONS['get_gift_card_order_preview']['data_schema']
    result = default_value(schema)
    result['card'].update({k: v for k, v in card.items() if k in result['card']})
    result['receiver'].update({k: v for k, v in receiver.items() if k in result['receiver']})
    if card.get('amount') is not None:
        result['card'].update(priced(card))
    return result


def priced(card):
    value = amount(card.get('amount'))
    require(value in {r['amount'] for r in CHARGES}, 'این مبلغ در فهرست مبالغ مجاز شبیه‌ساز نیست')
    package = next((r for r in PACKAGES if r['id'] == (1 if card.get('packagingId') is None else card['packagingId'])), None)
    require(package is not None and package['isAvailable'], 'بسته‌بندی انتخابی در دسترس نیست')
    design = next((r for r in DESIGNS if r['id'] == (1 if card.get('designId') is None else card['designId']) and r['isAvailable']),None)
    text_id = card.get('textId', 1)
    text = next((r for r in TEXTS if r['id'] == text_id),None)
    require(design is not None and (text_id is None or text is not None), 'طرح یا پیام انتخابی در دسترس نیست')
    return {'amount': value, 'packagingId': package['id'], 'packagingPrice': package['price'],
            'packagingType': package['title'], 'wage': WAGE, 'previewWageAmount': WAGE,
            'tax': TAX, 'deliveryPrice': DELIVERY_PRICE, 'designId': design['id'],
            'designUrl': design['imageUrl'], 'textId': text['id'] if text else None, 'text': text['text'] if text else None,
            'totalPayment': value + WAGE + TAX + DELIVERY_PRICE + package['price']}


def own_order(orders, request_id, national, *, item_id=None, receiver_allowed=False):
    record = orders.get(integer_id(request_id))
    if record is None:
        raise denied()
    if record['owner'] != national and not (
            receiver_allowed and record['receiver']['nationalCode'] == national and record['step'] == 2):
        raise denied()
    if item_id is not None and integer_id(item_id) != str(record['id']):
        raise denied()
    return record


def normalized_name(value):
    return " ".join(value.translate(str.maketrans("يك", "یک")).replace("\u200c", " ").split()).casefold()

def validated_recipient(state, owner, receiver):
    from ..demo_v2.recipients import external_identity
    national = receiver.get('nationalCode') or owner
    user = state['users'].get(national)
    identity = ((user['customerInfo']['customerFullName'], user['mobileNumber'])
                if user else external_identity(state, national))
    require(identity is not None, 'گیرنده در فهرست آزمایشی یافت نشد')
    name, mobile = identity
    require(not receiver.get('phoneNumber') or receiver['phoneNumber'] == mobile, 'شماره همراه گیرنده تطابق ندارد')
    require(receiver.get('donated') in (None, national != owner), 'نوع گیرنده تطابق ندارد')
    require(not receiver.get('fullName') or normalized_name(receiver['fullName']) == normalized_name(name),
            'نام گیرنده تطابق ندارد')
    return national, name, mobile


def address(receiver):
    return ' / '.join(str(receiver.get(k) or '') for k in ('province', 'city', 'address', 'houseNumber', 'floor'))


def dispatch(sim, op, p, s, u, national, session, tracking=None):
    orders = s['v21']['gift_orders']
    # Independent login groups must never share mutable preview state.
    drafts = u['_v21'].get('gift_drafts_by_session', {})
    draft = copy.deepcopy(drafts.get(session['group'], {'card': {}, 'receiver': {}}))
    if op == 'get_gift_card_agreements':
        return 'SYNTHETIC ONLY: مبالغ و هزینه‌ها آزمایشی‌اند. مبلغ اسمی کارت با هزینه نهایی فرق دارد. طرح و بسته‌بندی از گزینه‌های موجود انتخاب می‌شوند؛ هیچ کارت واقعی صادر نمی‌شود.'
    if op == 'get_gift_card_introduction':
        return 'SYNTHETIC ONLY: کارت هدیه آزمایشی با انتخاب مناسبت، طرح، متن، بسته‌بندی و مبلغ اسمی آماده می‌شود. اطلاعات و قیمت‌ها صرفاً نمونه‌اند؛ هیچ کارت واقعی صادر یا ارسال نمی‌شود.'
    if op == 'get_gift_card_design_availability':
        return None  # Document table explicitly says null; success indicates availability in demo.
    if op == 'get_gift_card_tags':
        return {'items': copy.deepcopy(TAGS)}
    if op in ('get_gift_card_designs', 'get_gift_card_texts'):
        tag=int(integer_id(p['tagId']))
        require(tag in {r['id'] for r in TAGS}, 'مناسبت انتخابی در دسترس نیست')
        values=DESIGNS if op == 'get_gift_card_designs' else TEXTS
        return {'items': copy.deepcopy([r for r in values if tag==1 or r['id']==tag])}
    if op == 'get_gift_card_packages':
        return {'items': copy.deepcopy(PACKAGES)}
    if op == 'get_gift_card_package_detail':
        ident=int(integer_id(p['id']))
        package=next((r for r in PACKAGES if r['id']==ident),None)
        require(package is not None, 'بسته‌بندی انتخابی در دسترس نیست')
        return copy.deepcopy(package)
    if op == 'get_gift_card_charges':
        return {'items': copy.deepcopy(CHARGES)}
    if op == 'inquiry_gift_card_financial':
        return {'isEligible': True, 'failedInquiryType': 1, 'message': 'SYNTHETIC ONLY: نتیجه شبیه‌سازی شده است و استعلام واقعی صورت نگرفت.'}
    if op == 'inquiry_gift_card_postal_code':
        require(len(p['postalCode']) == 10 and p['postalCode'].isascii() and p['postalCode'].isdigit(),
                'کد پستی آزمایشی باید ده رقم باشد')
        from ..demo_v2.recipients import delivery_address
        return delivery_address(s, p['postalCode'])
    if op == 'get_gift_card_user_information':
        return {'fullName': u['customerInfo']['customerFullName'], 'nationalCode': national,
                'phoneNumber': u['mobileNumber']}
    if op == 'update_gift_card_order_preview':
        # The bank request model is opaque. Demo interpretation is deliberately bounded.
        response = OPERATIONS['get_gift_card_order_preview']['data_schema']
        for part in ('card', 'receiver'):
            value = p['orderPreview'][part]
            if value is None:
                continue  # Explicit local merge policy: null leaves this part unchanged.
            subset = copy.deepcopy(response['properties'][part])
            subset['required'] = []
            try:
                validate(subset, value)
            except ContractError:
                raise BankError('شبیه‌ساز این ساختار پیش‌فاکتور را تفسیر نمی‌کند؛ قرارداد بانک ناقص است', 409, 409) from None
            if part == 'card':
                allowed = {'cardPropertyId', 'sourceDepositNumber', 'pan', 'amount', 'packagingId', 'designId', 'textId'}
                if set(value) - allowed:
                    raise BankError('قیمت و کارمزد پیش‌فاکتور فقط توسط شبیه‌ساز محاسبه می‌شود', 409, 409)
                if value.get('sourceDepositNumber'):
                    sim.account(s, value['sourceDepositNumber'], national)
            draft[part].update(copy.deepcopy(value))
        if draft['card'].get('amount') is not None:
            priced(draft['card'])  # Validate before committing any draft mutation.
        rec=draft['receiver']
        if rec.get('nationalCode'):
            validated_recipient(s, national, rec)
        active_groups={item['group'] for item in s['sessions'].values() if item['owner']==national and item['expires']>now()}
        u['_v21']['gift_drafts_by_session']={key:value for key,value in drafts.items() if key in active_groups}
        # An explicitly registered new preview can be issued once. Repeating the
        # tracked issuance for the same unchanged preview never creates a new order.
        draft.pop('issuedRequestId',None)
        u['_v21']['gift_drafts_by_session'][session['group']]=draft
        return {}
    if op == 'get_gift_card_order_preview':
        rid = integer_id(p['requestId'], zero=True)
        if rid == '0':
            return preview(draft['card'], draft['receiver'])
        record = own_order(orders, p['requestId'], national)
        # Issued orders have immutable prices, not today's catalogue prices.
        return {'card':copy.deepcopy(record['card']),'receiver':copy.deepcopy(record['receiver'])}
    if op == 'issue_gift_card':
        requested=p['cardInformation']; receiver=p['receiver']; rid=requested.get('requestId')
        card_fields={'cardPropertyId','sourceDepositNumber','pan','amount','packagingId','designId','textId'}
        receiver_fields=set(OPERATIONS['get_gift_card_order_preview']['data_schema']['properties']['receiver']['properties'])
        if rid is not None:
            record=own_order(orders,rid,national)
            require(record['step']==1 and record['result'] is None,'سفارش قبلاً پرداخت شده یا قابل ادامه نیست')
            # Resume from the stored order, independent of any current-session draft.
            card=record['card'];rec=record['receiver']
            require(all(card.get(k)==v for k,v in requested.items() if k!='requestId') and
                    all(rec.get(k)==v for k,v in receiver.items()),'اطلاعات سفارش قبلی تغییر کرده است')
            if tracking:
                require(set(requested)==card_fields|{'requestId'} and set(receiver)==receiver_fields,'اطلاعات کامل سفارش لازم است')
        else:
            if tracking:
                # Only a complete, explicitly saved and unissued current preview
                # may be issued by the assistant. Nulls are explicit, not merges.
                require(set(requested)==card_fields|{'requestId'} and set(receiver)==receiver_fields,'اطلاعات کامل پیش‌فاکتور لازم است')
                require(not draft.get('issuedRequestId'),'پیش‌فاکتور قبلاً صادر شده است؛ سفارش ناتمام را ادامه دهید')
                expected=preview(draft['card'],draft['receiver'])
                require(expected['card'].get('amount') is not None and all(expected['card'].get(k)==requested[k] for k in card_fields)
                        and all(expected['receiver'].get(k)==receiver[k] for k in receiver_fields),'پیش‌فاکتور تغییر کرده است')
                card={k:requested[k] for k in card_fields};rec=copy.deepcopy(receiver)
            else:
                # Legacy standalone callers can still use the documented partial model.
                card={**draft['card'],**{k:v for k,v in requested.items() if k!='requestId'}}
                rec={**draft['receiver'],**receiver}
            source=card.get('sourceDepositNumber')
            account,_,_=sim.account(s,source,national)
            card['sourceDepositNumber']=account['depositNumber']
            card.update(priced(card))
            target, name, mobile = validated_recipient(s, national, rec)
            rec = preview({}, rec)['receiver']
            rec.update(nationalCode=target, fullName=rec.get('fullName') if tracking else name,
                       phoneNumber=mobile, donated=target != national)
            final_card=preview(card,rec)['card']
            sig=digest(json.dumps({'card':final_card,'receiver':rec},sort_keys=True,separators=(',',':')))
            rid,ident=sim.new_id(s),sim.new_id(s)
            record={'owner':national,'requestId':rid,'id':ident,'tracker':token(),'card':final_card,'receiver':rec,'business_signature':sig,
                    'step':1,'result':None,'verify_signature':None,'created':now(),'pan':None}
            card=final_card
            orders[str(rid)]=record
            if tracking:
                draft['issuedRequestId']=rid
                u['_v21'].setdefault('gift_drafts_by_session',{})[session['group']]=draft
        account,_,_=sim.account(s,card['sourceDepositNumber'],national)
        if card.get('pan'):
            source_card,_,_=sim.card(s,card['pan'],national)
            require(source_card['depositNumber']==account['depositNumber'] and source_card['state']==1 and not source_card.get('_temporary_blocked',False),'کارت و سپرده مبدأ تطابق ندارند یا کارت مسدود است')
        sim.check_debit(s,national,account['depositNumber'],card['totalPayment'],'gift_card')
        purpose='gift-card:'+str(record['requestId'])
        # Only the newest explicit issuance/resume owns the OTP challenge.
        for key in list(s['otps']):
            if key.endswith(':'+purpose):del s['otps'][key]
        record['payment_grant']={'group':session['group'],'operation_ref':tracking['operation_ref'] if tracking else None}
        sim.issue_otp(s,session,purpose)
        return {'requestId':record['requestId'],'tracker':record['tracker']}
    if op == 'verify_gift_card_payment_otp':
        record = own_order(orders, p['requestId'], national, item_id=p['id'])
        require(p['tracker'] == record['tracker'], 'کد رهگیری مطابقت ندارد')
        # Tracked payments are recovered by their signed journal, not by an OTP digest.
        signature = None if tracking else digest(json.dumps(p, sort_keys=True, separators=(',', ':')))
        if record['step']==2:
            # A different tracked operation cannot inherit success from an already paid
            # order. The original tracked operation is recovered via status lookup.
            require(tracking is None and not record.get('payment_tracking') and record['result'] is not None,'سفارش قبلاً پرداخت شده است؛ فقط وضعیت را استعلام کنید')
            require(signature == record['verify_signature'], 'درخواست قبلاً با ورودی دیگری پرداخت شده است')
            return record['result']
        grant=record.get('payment_grant')
        if grant:
            require(grant['group']==session['group'],'رمز به نشست جاری تعلق ندارد')
            if grant.get('operation_ref') is not None:
                require(tracking is not None and tracking['operation_ref']==grant['operation_ref'],'تأیید پرداخت با درخواست صدور مطابقت ندارد')
        card = record['card']
        if card.get('pan'):
            c, _, _ = sim.card(s, card['pan'], national)
            require(c['state'] == 1 and not c.get('_temporary_blocked', False), 'کارت مبدأ فعال نیست')
        sim.check_debit(s, national, card['sourceDepositNumber'], card['totalPayment'], 'gift_card')
        sim.verify_otp(s, session, 'gift-card:' + str(record['requestId']), p['otp'])
        payment = sim.record_payment(s, national, card['sourceDepositNumber'], None,
                                     card['totalPayment'], 'gift_card', 'خرید کارت هدیه با احتساب هزینه صدور و ارسال')
        if tracking:
            record['payment_tracking']=dict(tracking)
        record['step'] = 2
        record['pan'] = str(9_000_000_000_000_000 + record['id'])
        record['transactionId'] = payment['id']
        record['verify_signature'] = signature
        record.pop('payment_grant',None)
        record['result'] = {'pan': record['pan'], 'maxDeliveryDate': now() + 7 * 86400,
                            'fullAddress': address(record['receiver']), 'currentStatus': 2}
        return record['result']
    if op == 'get_gift_cards':
        require(p['step'] in (0, 1, 2), 'مرحله شبیه‌ساز باید 0 یا 1 یا 2 باشد')
        records = [r for r in orders.values() if r['step'] == p['step'] and (
            r['owner'] == national if p['donated'] else
            r['receiver']['nationalCode'] == national and (r['owner'] == national or r['step'] == 2))]
        records.sort(key=lambda r: r['id'], reverse=True)
        selected, _ = paged(records, p)
        return {'items': [{'requestId': r['requestId'], 'id': r['id'], 'amount': r['card']['amount'],
                    'wage': r['card']['wage'], 'cardType': 'کارت هدیه آزمایشی', 'pan': r['pan'], 'date': r['created'],
                    'actionDescription': 'سفارش کارت هدیه آزمایشی', 'status': r['step'],
                    'statusDescription': 'پرداخت‌شده آزمایشی' if r['step'] == 2 else 'در انتظار پرداخت آزمایشی',
                    'tracker': r['tracker']} for r in selected],
                'totalCount': len(records), 'pageSize': int(p['pageSize']) or 20, 'pageNumber': int(p['pageNumber'])}
    if op == 'get_gift_card_detail':
        record = own_order(orders, p['requestId'], national, item_id=p['id'], receiver_allowed=True)
        result = sim.shape(op)
        card = result['card']
        for key in card:
            if key in record['card']:
                card[key] = record['card'][key]
        card.update(requestId=record['requestId'], id=record['id'], status=record['step'],
                    statusDescription='پرداخت‌شده آزمایشی' if record['step'] == 2 else 'در انتظار پرداخت آزمایشی', pan=record['pan'], tracker=record['tracker'],
                    cardText=record['card'].get('text'))
        if record['owner'] != national:
            card['sourceDepositNumber'] = None
        rec = record['receiver']
        result['receiver'].update(fullName=rec['fullName'], phoneNumber=rec['phoneNumber'],
                                  fullAddress=address(rec), postalCode=rec['postalCode'], deliveryDate=rec['deliveryDate'])
        result['warningMessage'] = 'SYNTHETIC ONLY: این کارت، پرداخت و ارسال آزمایشی هستند.'
        return result
    raise RuntimeError('Missing gift-card operation')
