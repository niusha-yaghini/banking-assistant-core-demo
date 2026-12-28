"""Stateful OFFLINE simulator for all documented operations.
No network, SMS, settlement, core-banking, credit decision or real authentication
is performed here. See docs/DECISIONS.md for explicitly local demo policies.
"""
from __future__ import annotations
import hashlib
import hmac
import json
import copy
from contextlib import nullcontext
import secrets
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal, InvalidOperation
from .contracts import OPERATIONS, default_value, validate, ContractError
from .errors import BankError, denied, expired
from .store import StateStore, digest, password_hash, password_matches
from . import external_destinations as external
from .state_rows import OWNER_SERVICE_READS, SERVICE_READ_PARTS, QuotaBookings, StatementLedger
from . import demo_identity

TYPE_IDS={'own':1,'internal':2,'satna':3,'paya':4,'card':6,'pol':7}
TITLES={'own':'بین حساب‌های خود','internal':'داخلی','satna':'ساتنا','paya':'پایا','card':'کارت به کارت','pol':'پل'}
DEMO_LIMIT=1_000_000_000_000  # Local fixture limit, NOT the bank's published limit.

# Only independently audited, non-mutating reads may use a WAL snapshot.
# Operations that issue OTPs/tokens, reserve quotes, update a journal, or carry
# an execution tracking header MUST continue to use the write transaction.
SNAPSHOT_READ_OPERATIONS = frozenset({
    'get_customer_deposits', 'get_my_cards', 'get_customer_info',
    'get_categorized_transaction_report', 'get_transfer_limits',
    'get_transfer_deposit_and_card_list', 'convert_card_number_to_iban',
    'get_loan_list', 'get_installments', 'get_loan_detail',
    'get_loan_owner_info', 'get_installments_others',
    'get_transaction_detail', 'get_transfer_transaction',
}) | OWNER_SERVICE_READS | frozenset(SERVICE_READ_PARTS)

# Explicit synthetic test profile. These values are deliberately not copied
# from CBI circulars and must never be treated as production/customer limits.
TRANSFER_POLICY_PROFILES = {
    "p4-diverse-v1": {
        "version":"p4-diverse-v1","simulationOnly":True,"currency":"IRR",
        "effective_from":"2026-11-07","effective_to":None,
        "source":"LOCAL_SYNTHETIC_FIXTURE_NOT_REGULATION",
        "scope":"SIMULATOR_CUSTOMER_ACCOUNT_CARD_CHANNEL",
        "timezone":"Asia/Tehran","weekend_weekdays":[4],"holidays":[],
        "customer_shared":{"daily_irr":9_000_000_000,"monthly_irr":45_000_000_000},
        "rails":{
            "own":{"min_irr":1,"max_irr":3_000_000_000,"daily_irr":6_000_000_000,"monthly_irr":30_000_000_000,"fee_irr":0},
            "internal":{"min_irr":1,"max_irr":1_700_000_000,"daily_irr":2_800_000_000,"monthly_irr":11_000_000_000,"fee_irr":1_700},
            "satna":{"min_irr":1_250_000_000,"max_irr":18_000_000_000,"daily_irr":24_000_000_000,"monthly_irr":60_000_000_000,"fee_irr":18_000},
            "paya":{"min_irr":1,"max_irr":1_650_000_000,"daily_irr":3_400_000_000,"monthly_irr":17_000_000_000,"fee_irr":8_500},
            "pol":{"min_irr":1,"max_irr":720_000_000,"daily_irr":1_300_000_000,"monthly_irr":5_500_000_000,"fee_irr":4_200,"incoming_count_daily":4},
            "card":{"min_irr":1,"max_irr":125_000_000,"daily_irr":420_000_000,"monthly_irr":2_100_000_000,"fee_irr":2_600}
        },
        "calendar":{"satna_open":"08:00","satna_close":"15:00",
                    "paya_cycles":["09:00","12:00","15:00"],"paya_business_days_only":True}
    }
}

# An offline scenario for the hosted Sepah demo. Keep the original synthetic
# quote unchanged for deployments that explicitly selected it.
sepah_demo = copy.deepcopy(TRANSFER_POLICY_PROFILES["p4-diverse-v1"])
sepah_demo.update(version="sepah-demo-v1", effective_from="2026-11-24")
sepah_demo["rails"]["card"]["max_irr"] = 200_000_000
TRANSFER_POLICY_PROFILES[sepah_demo["version"]] = sepah_demo

# Non-branch rails announced by the Central Bank on 18 Aban 1405.
# https://cbi.ir/showitem/36719.aspx
# The demo models the interbank card ceiling of 15 million Toman per transfer.
# Keep the simulator's other channel, account and customer constraints.
sepah_aban = copy.deepcopy(sepah_demo)
sepah_aban.update(version="sepah-demo-v2", effective_from="2026-11-09")
sepah_aban["rails"]["satna"]["min_irr"] = 2_000_000_000
sepah_aban["rails"]["paya"]["max_irr"] = 3_000_000_000
sepah_aban["rails"]["pol"].update(max_irr=2_000_000_000, daily_irr=2_000_000_000, incoming_count_daily=5)
sepah_aban["rails"]["card"]["max_irr"] = 150_000_000
TRANSFER_POLICY_PROFILES[sepah_aban["version"]] = sepah_aban


def now(): return int(time.time())
def token(): return secrets.token_urlsafe(32)
def iso(ts=None): return datetime.fromtimestamp(now() if ts is None else ts,timezone.utc).isoformat()
def require(condition,message='ورودی نامعتبر یا عدم امکان انجام عملیات'):
    if not condition: raise BankError(message)

def amount(value):
    try: d=Decimal(str(value))
    except InvalidOperation: raise BankError() from None
    require(not isinstance(value,bool) and d.is_finite() and d>0 and d==d.to_integral_value() and d<2**63,
            'مبلغ شبیه‌ساز باید عدد صحیح مثبت ریال باشد')
    return int(d)

def page_bounds(p):
    n=p.get('pageNumber',0); size=p.get('pageSize',20)
    require(isinstance(n,(int,float)) and n>=0 and int(n)==n,'شماره صفحه نامعتبر است')
    require(isinstance(size,(int,float)) and size>=0 and int(size)==size and size<=1000,'اندازه صفحه نامعتبر است')
    n=int(n);size=int(size) or 20
    return n * size, size

def paged(items,p):
    offset, size = page_bounds(p)
    return items[offset:offset+size],offset+size<len(items)

class Simulator:
    def __init__(self,settings,store:StateStore):
        if settings.mode != 'simulator':raise ValueError('External simulator state must never serve forward mode')
        self.settings=settings;self.store=store

    def _quota_snapshot_args(self):
        at = now()
        day = self._tehran(at).replace(hour=0, minute=0, second=0, microsecond=0, fold=0)
        month = day.replace(day=1)
        next_month = (month + timedelta(days=32)).replace(day=1)
        return at, (month.timestamp(), next_month.timestamp(), day.timestamp(),
                    (day + timedelta(days=1)).timestamp()), TYPE_IDS

    def _read_snapshot(self, operation, bearer):
        if operation == 'get_transfer_limits' and self.transfer_profile() is not None:
            return self.store.limit_snapshot(bearer, *self._quota_snapshot_args())
        return self.store.snapshot(operation, bearer)

    def authenticated_scope(self, state, bearer, claimed_identity='', *, bank_session=True):
        session=state['sessions'].get(digest(bearer))
        if not session or session['expires']<=now():raise denied()
        national=session['owner'];user=state['users'].get(national)
        if not user or not user['active']:raise denied()
        if claimed_identity and not hmac.compare_digest(national.encode(),claimed_identity.encode()):raise denied()
        if bank_session:
            if session['bank_until']==0:raise denied()
            if session['bank_until']<=now():raise expired()
        return national,user,session

    def lookup_operation(self, query, bearer, claimed_identity=''):
        from .operation_tracking import status_document
        state=self.store.snapshot('lookup_operation', bearer)
        national,_,_=self.authenticated_scope(state,bearer,claimed_identity)
        return status_document(state,national,query)

    def reconciliation_capabilities(self, bearer, claimed_identity=''):
        from .operation_tracking import capabilities
        self.authenticated_scope(self.store.snapshot('reconciliation_capabilities', bearer),bearer,claimed_identity)
        return capabilities()

    def installment_schedule(self, query, bearer, claimed_identity=''):
        from .installment_schedule import document
        state = self.store.snapshot('installment_document', bearer)
        national, _, _ = self.authenticated_scope(state, bearer, claimed_identity)
        return document(state, national, query)

    def installment_rows(self, query, bearer, claimed_identity=''):
        from .installment_rows import document
        state = self.store.snapshot('installment_document', bearer)
        national, _, _ = self.authenticated_scope(state, bearer, claimed_identity)
        return document(state, national, query)

    def invoke(self,operation,p,bearer='',claimed_identity='',tracking=None,installment_guard=None):
        import os
        review = os.environ.get("OBA_LOCAL_REVIEW") == "1"
        if review and operation not in {"get_token", "login_um"} and OPERATIONS[operation].get("read_only") is not True:
            raise BankError("RD2_REVIEW_READ_ONLY", 403, 403)
        from .operation_tracking import ensure_new,save_record,valid_tracking,replay_guarded_installment
        from .installment_schedule import valid_guard
        if tracking is not None and (not valid_tracking(tracking) or OPERATIONS[operation]['read_only'] or operation in ('get_token','login_um')):
            raise BankError('پیگیری این درخواست در افزونهٔ شبیه‌ساز مجاز نیست',400,400)
        if installment_guard is not None and (not valid_guard(installment_guard)
                or operation != 'pay_installment' or tracking is None or tracking['phase_ref'] != 'FINAL:0'):
            raise BankError('محافظ قسط فقط برای پرداخت نهایی پیگیری‌شده مجاز است',400,400)
        # Password verification is CPU-bound. A read snapshot lets other
        # logins and unrelated writes proceed while PBKDF2 runs. The granting
        # transaction below rechecks the live bearer, owner and credentials.
        verified_login = None
        verify_seconds = 0.0
        if operation == 'login_um' and 'mobileNumber' not in p:
            p = dict(p)
            verify_start = time.perf_counter()
            checks = self.store.snapshot('get_customer_info', bearer)
            owner, user, _ = self.authenticated_scope(checks, bearer, claimed_identity, bank_session=False)
            if user['userName'] != p['userName'] or not password_matches(p['password'], user['password_hash']):
                raise denied()
            verified_login = (owner, user['userName'], user['password_hash'])
            verify_seconds = time.perf_counter() - verify_start
        deferred=None;result=None
        if operation in SNAPSHOT_READ_OPERATIONS and tracking is None and installment_guard is None:
            # The same authorization, hosted identity translation, review guards,
            # dispatch and response validation run below on a consistent snapshot.
            if review:
                context = nullcontext(self.store.snapshot(operation, bearer))
            elif operation == 'get_categorized_transaction_report':
                context = self.store.statement_snapshot(bearer)
            else:
                context = nullcontext(self._read_snapshot(operation, bearer))
        else:
            quota = (self._quota_snapshot_args() if operation == 'validate_smart_transfer'
                     and not review and tracking is None and self.transfer_profile() is not None else None)
            context = self.store.transaction(operation, bearer=bearer, principal=p.get('nationalCode'),
                                             verify_seconds=verify_seconds, tracked=tracking is not None,
                                             quote_quota=quota)
        with context as work:
            s = work.data if tracking is not None else work
            aliases = s.get(demo_identity.STATE_KEY, {})
            p = demo_identity.translate(p, aliases.get('incoming'))
            before_review = copy.deepcopy({k: v for k, v in s.items() if k != "sessions"}) if review else None
            try:
                if operation=='get_token':
                    national=p['nationalCode'];u=s['users'].get(national)
                    if not u or u['mobileNumber']!=p['mobileNumber'] or not u['active']: raise denied()
                    if claimed_identity and not hmac.compare_digest(national.encode(),claimed_identity.encode()): raise denied()
                    raw=token();ttl=now()+3600
                    s['sessions'][digest(raw)]={'owner':national,'expires':ttl,'bank_until':0,'group':token()}
                    result={'accessToken':raw,'expiredAt':ttl}
                else:
                    session=s['sessions'].get(digest(bearer))
                    if not session or session['expires']<=now(): raise denied()
                    national=session['owner'];u=s['users'].get(national)
                    if not u or not u['active']: raise denied()
                    for claimed in (claimed_identity,p.get('nationalCode','')):
                        if claimed and not hmac.compare_digest(national.encode(),claimed.encode()): raise denied()
                    if OPERATIONS[operation]['bank_session']:
                        if session['bank_until']==0: raise denied()
                        if session['bank_until']<=now(): raise expired()
                    if tracking is not None:
                        # This reservation and the eventual business effect are
                        # serialized in the SAME SQLite state transaction.
                        if installment_guard is not None:
                            replay = replay_guarded_installment(s,national,tracking,operation,p,self.settings.api_key,installment_guard)
                            if replay is not None:
                                answer = {'data':replay,'statusCode':OPERATIONS[operation]['success_status_code'],
                                    'message':'با موفقیت انجام شد','isSuccess':True}
                                validate(OPERATIONS[operation]['response_schema'],answer)
                                return answer
                        ensure_new(s,national,tracking,operation,p,self.settings.api_key,installment_guard)
                        try:
                            result=(self.dispatch(operation,p,s,u,national,session,tracking=tracking)
                                if operation in {'issue_gift_card','verify_gift_card_payment_otp'} else self.dispatch(operation,p,s,u,national,session)
                                if installment_guard is None else
                                self.dispatch(operation,p,s,u,national,session,installment_guard=installment_guard))
                            candidate={'data':result,'statusCode':OPERATIONS[operation]['success_status_code'],
                                       'message':'با موفقیت انجام شد','isSuccess':True}
                            validate(OPERATIONS[operation]['response_schema'],candidate)
                        except BankError as exc:
                            if not getattr(exc,'persist',False):
                                work.restore()
                            # Authentication was already checked. A rejected
                            # local transaction is a documented non-effect;
                            # preserve only legitimate OTP attempt counters.
                            save_record(s,national,tracking,operation,p,self.settings.api_key,rejected=True,
                                installment_guard=installment_guard,rejection=exc)
                            deferred=exc
                        except ContractError:
                            # The outer transaction rolls back BOTH the effect
                            # and tracking row. An internal schema fault is not
                            # a business rejection that the caller may retry.
                            raise BankError('خطای قرارداد داخلی شبیه‌ساز؛ عملیات ثبت نشد',500,500) from None
                        else:
                            allocation = (s['transactions'].get(str(result.get('transactionId')), {}).get('installment_allocation')
                                if installment_guard is not None and type(result) is dict else None)
                            save_record(s,national,tracking,operation,p,self.settings.api_key,data=result,
                                installment_guard=installment_guard,allocation_evidence=allocation)
                    elif operation == 'login_um' and verified_login == (national, u['userName'], u['password_hash']):
                        result = self._issue_login_grant(s, u, session)
                    else:
                        result=self.dispatch(operation,p,s,u,national,session)
                if deferred is not None:
                    # Commit the local rejection evidence, then preserve the
                    # original HTTP error outside the transaction.
                    continue_validation=False
                else:
                    continue_validation=True
                answer={'data':demo_identity.translate(result, aliases.get('outgoing')),'statusCode':OPERATIONS[operation]['success_status_code'],
                        'message':'با موفقیت انجام شد','isSuccess':True}
                try:
                    if continue_validation:validate(OPERATIONS[operation]['response_schema'],answer)
                except ContractError:
                    # Roll back financial mutations rather than commit an invalid response.
                    raise BankError('خطای قرارداد داخلی شبیه‌ساز؛ عملیات ثبت نشد',500,500) from None
            except BankError as exc:
                # OTP attempt counters must survive rejected attempts; other failures roll back.
                if not getattr(exc,'persist',False): raise
                deferred=exc
            if review and {k: v for k, v in s.items() if k != "sessions"} != before_review:
                raise BankError("RD2_REVIEW_READ_ONLY", 403, 403)
        if deferred: raise deferred
        return answer

    def shape(self,op,**changes):
        value=default_value(OPERATIONS[op]['data_schema'])
        if not isinstance(value,dict): value={}
        value.update(changes)
        return value

    def account(self,s,number,owner=None,*,allow_external=False):
        for national,u in s['users'].items():
            for d in u['deposits']:
                if number in (d['depositNumber'],d['depositIban']):
                    if owner is not None and national!=owner: raise denied()
                    return d,national,u
        found=external.lookup_account(s,number)
        if found:
            if owner is not None:raise denied()
            if allow_external:return found
        raise BankError('سپرده در داده‌های مصنوعی شبیه‌ساز وجود ندارد')

    def card(self,s,pan,owner=None,*,allow_external=False):
        for national,u in s['users'].items():
            for c in u['cards']:
                if c['cardNumber']==pan:
                    if owner is not None and national!=owner: raise denied()
                    return c,national,u
        found=external.lookup_card(s,pan)
        if found:
            if owner is not None:raise denied()
            if allow_external:return found
        raise BankError('کارت در داده‌های مصنوعی شبیه‌ساز وجود ندارد')

    def destination_card(self,s,pan):
        pan=external.normalize(pan)
        # Known fixtures retain their historical identifiers. Only unknown
        # inputs need the structural checks of the open synthetic directory.
        try:found=self.card(s,pan,allow_external=True)
        except BankError:
            if self.settings.external_destinations != 'synthetic':
                raise BankError('مقصد در دفتر آزمایشی یافت نشد', status_code=464) from None
            _,owner,user,card=external.materialize(s,pan,'CARD');found=card,owner,user
        if found[0].get('_external_id') and not found[0].get('_seeded_contact') and self.settings.external_destinations != 'synthetic':
            raise BankError('مقصد بیرونی در حالت seeded-only شبیه‌ساز مجاز نیست', status_code=464)
        return found

    def destination_account(self,s,number,rail=None):
        number=external.normalize(number)
        try:found=self.account(s,number,allow_external=True)
        except BankError:
            if self.settings.external_destinations != 'synthetic':
                raise BankError('مقصد در دفتر آزمایشی یافت نشد', status_code=464) from None
            kind='IBAN' if number.startswith('IR') else 'ACCOUNT'
            found=external.materialize(s,number,kind)[:3]
        if (found[0].get('_external_kind') and not found[0].get('_seeded_contact')
                and self.settings.external_destinations != 'synthetic'):
            raise BankError('مقصد بیرونی در حالت seeded-only شبیه‌ساز مجاز نیست', status_code=464)
        if rail:require(external.rail_allowed(found[0],rail),'روش انتقال با نوع مقصد آزمایشی سازگار نیست')
        return found

    def loan(self,s,number,owner=None,allow_saved=True):
        for national,u in s['users'].items():
            if number in u['loans']:
                if owner is not None and national!=owner:
                    saved=s['users'][owner]['saved_loans'].values()
                    if not allow_saved or not any(r['loanNumber']==number for r in saved): raise denied()
                return u['loans'][number],national,u
        raise BankError('تسهیلات در داده‌های مصنوعی شبیه‌ساز وجود ندارد')

    def destination(self,s,value):
        value=external.normalize(value)
        if value.isdigit() and len(value)==16:
            c,n,u=self.destination_card(s,value);d,_,_=self.account(s,c['depositNumber'],allow_external=True);return d,n,u,c
        d,n,u=self.destination_account(s,value)
        c=next((x for x in u['cards'] if x['depositNumber']==d['depositNumber']),None)
        return d,n,u,c

    def otp_key(self,session,purpose): return session['group']+':'+purpose
    def issue_otp(self,s,session,purpose):
        s['otps'][self.otp_key(session,purpose)]={'hash':digest(self.settings.simulation_otp),
            'expires':now()+120,'attempts':0,'used':False}
    def verify_otp(self,s,session,purpose,value,consume=True):
        o=s['otps'].get(self.otp_key(session,purpose))
        require(o is not None and not o['used'] and o['expires']>now() and o['attempts']<5,'رمز تأیید موجود نیست یا منقضی شده است')
        if not hmac.compare_digest(digest(value),o['hash']):
            o['attempts']+=1
            exc=BankError('رمز تأیید نادرست است');exc.persist=True;raise exc
        if consume:o['used']=True
    def verified_token(self,s,session,purpose,value):
        record=s['verified'].get(digest(value))
        require(record and record['group']==session['group'] and record['purpose']==purpose
                and record['expires']>now() and not record['used'],'توکن تأیید معتبر نیست')
        record['used']=True
    def new_id(self,s):
        value=s['next_id'];s['next_id']+=1;return value
    def scoped_pending(self,s,session,tracker,kind=None):
        item=s['pending'].get(tracker)
        if not item or item['group']!=session['group']: raise denied()
        if kind is not None and item['kind']!=kind: raise BankError('نوع عملیات با رهگیری مطابقت ندارد')
        if not item.get('result'):require(item['expires']>now(),'درخواست انتقال منقضی شده است')
        return item
    def transfer_profile(self):
        name=getattr(self.settings,'transfer_profile','legacy-demo')
        if name=='legacy-demo':return None
        profile=TRANSFER_POLICY_PROFILES.get(name)
        require(profile is not None and profile.get('simulationOnly') is True,
                'پروفایل سیاست انتقال شبیه‌ساز معتبر نیست')
        return profile

    @staticmethod
    def _tehran(ts=None):
        return datetime.fromtimestamp(now() if ts is None else ts,ZoneInfo('Asia/Tehran'))

    @staticmethod
    def _pending_owner(s,q):
        if q.get('owner'):return q['owner']
        group=q.get('group')
        return next((session.get('owner') for session in s.get('sessions',{}).values()
                     if session.get('group')==group),None)

    def _period_used(self,s,national,*,kind=None,source=None,period='day',exclude_pending=None,
                     card_ref=None,exclude_payment_id=None,at=None):
        at=now() if at is None else at
        current=self._tehran(at)
        def in_period(ts):
            dt=self._tehran(ts)
            if period=='day':return dt.date()==current.date()
            return (dt.year,dt.month)==(current.year,current.month)
        booked = s['transactions']
        if isinstance(booked, QuotaBookings):
            used = booked.used(kind, source, period, card_ref)
        else:
            used=sum(int(t.get('amount',0))+int(t.get('fee',0)) for t in s['transactions'].values()
                if t.get('owner')==national and (t.get('kind') in TYPE_IDS if kind is None else t.get('kind')==kind)
                and (source is None or t.get('source')==source)
                and (card_ref is None or t.get('sourceCard')==card_ref) and in_period(t.get('timestamp',0)))
        reserved=sum(int(q.get('amount',0))+int(q.get('fee',0)) for tracker,q in s['pending'].items()
            if tracker!=exclude_pending and self._pending_owner(s,q)==national and not q.get('result')
            and q.get('expires',0)>at and q.get('state') in ('inquiry','confirmed')
            and (q.get('kind') in TYPE_IDS if kind is None else q.get('kind')==kind)
            and (source is None or q.get('source')==source)
            and (card_ref is None or q.get('sourceCard')==card_ref)
            and in_period(q.get('created',at)))
        # Card payment tokens are short-lived reservations too. Their source
        # account/card are resolved only from the simulator's server-side
        # inquiry reference, never from client-supplied account metadata.
        for payment_id,payment in s.get('payments',{}).items():
            if payment_id==exclude_payment_id or payment.get('result') or payment.get('expires',0)<=at:
                continue
            ref=s.get('references',{}).get(payment.get('code'))
            if not ref or ref.get('group')!=payment.get('group'):continue
            owner=None;source_account=None
            for owner_id,user in s.get('users',{}).items():
                card=next((c for c in user.get('cards',[]) if c.get('cardNumber')==ref.get('source')),None)
                if card:owner=owner_id;source_account=card.get('depositNumber');break
            if owner!=national or source_account is None:continue
            if kind not in (None,'card') or (source is not None and source!=source_account):continue
            if card_ref is not None and card_ref!=ref.get('source'):continue
            created=payment.get('created',at)
            if in_period(created):
                # Payment-token reservations include the same synthetic fee
                # used by the card rail policy.
                reserved+=int(payment.get('amount',0))+int(payment.get('fee',0))
        return used,reserved

    def _incoming_pol_count(self,s,destination):
        bookings = s['transactions']
        at = bookings.at if isinstance(bookings, QuotaBookings) else now()
        today = self._tehran(at).date()
        used = (bookings.incoming.get(destination, 0) if isinstance(bookings, QuotaBookings)
                else sum(1 for t in bookings.values() if t.get('kind')=='pol'
                         and t.get('destination')==destination and self._tehran(t.get('timestamp',0)).date()==today))
        reserved=sum(1 for q in s['pending'].values() if q.get('kind')=='pol'
            and q.get('destination')==destination and not q.get('result') and q.get('expires',0)>at
            and self._tehran(q.get('created',at)).date()==today)
        return used,reserved

    def _rail_usage(self,s,national,source,kind,profile,exclude_pending=None,card_ref=None,exclude_payment_id=None,*,shared=None,at=None):
        at=now() if at is None else at
        card_scope=card_ref if kind=='card' else None
        daily_used,daily_reserved=self._period_used(s,national,kind=kind,source=source,period='day',
            exclude_pending=exclude_pending,card_ref=card_scope,exclude_payment_id=exclude_payment_id,at=at)
        monthly_used,monthly_reserved=self._period_used(s,national,kind=kind,source=source,period='month',
            exclude_pending=exclude_pending,card_ref=card_scope,exclude_payment_id=exclude_payment_id,at=at)
        if shared is None:
            shared={period:self._period_used(s,national,period=period,exclude_pending=exclude_pending,at=at)
                    for period in ('day','month')}
        shared_daily,shared_daily_reserved=shared['day']
        shared_monthly,shared_monthly_reserved=shared['month']
        rule=profile['rails'][kind]
        daily_remaining=max(0,min(rule['daily_irr']-daily_used-daily_reserved,
                                  profile['customer_shared']['daily_irr']-shared_daily-shared_daily_reserved))
        monthly_remaining=max(0,min(rule['monthly_irr']-monthly_used-monthly_reserved,
                                    profile['customer_shared']['monthly_irr']-shared_monthly-shared_monthly_reserved))
        return rule,daily_remaining,monthly_remaining

    def _schedule_allowed(self,kind,profile,at=None):
        at=at or self._tehran()
        cal=profile['calendar'];holiday=at.date().isoformat() in profile.get('holidays',[])
        business=at.weekday() not in profile['weekend_weekdays'] and not holiday
        if kind=='satna':
            start=datetime.strptime(cal['satna_open'],'%H:%M').time()
            end=datetime.strptime(cal['satna_close'],'%H:%M').time()
            return business and start<=at.time().replace(tzinfo=None)<=end
        if kind=='paya':
            if cal.get('paya_business_days_only') and not business:return False
            cycles=[datetime.strptime(value,'%H:%M').time() for value in cal.get('paya_cycles',[])]
            return not cycles or at.time().replace(tzinfo=None)<=max(cycles)
        return True

    def _synthetic_fee(self,kind,profile):
        return int(profile['rails'][kind]['fee_irr'])

    def _synthetic_quote(self,s,national,source,destination,kind,amount_value,profile,exclude_pending=None,card_ref=None,*,shared=None,at=None):
        rule,daily_remaining,monthly_remaining=self._rail_usage(
            s,national,source,kind,profile,exclude_pending=exclude_pending,card_ref=card_ref,shared=shared,at=at)
        fee=int(rule['fee_irr'])
        src,_,_=self.account(s,source,national)
        enough_balance=src['availableBalance']>=amount_value+fee
        incoming_ok=True
        if kind=='pol' and destination:
            used,reserved=self._incoming_pol_count(s,destination)
            incoming_ok=used+reserved < int(rule.get('incoming_count_daily',10**9))
        error = None
        if amount_value < rule['min_irr']:
            error = 'BELOW_MINIMUM'
        elif amount_value > rule['max_irr']:
            error = 'LIMIT_EXCEEDED'
        elif amount_value + fee > daily_remaining:
            error = 'DAILY_REMAINING_EXCEEDED'
        elif amount_value + fee > monthly_remaining:
            error = 'MONTHLY_REMAINING_EXCEEDED'
        elif not enough_balance:
            error = 'INSUFFICIENT_BALANCE'
        elif not incoming_ok:
            error = 'DESTINATION_INCOMING_COUNT_LIMIT'
        elif not self._schedule_allowed(kind,profile):
            error = 'OUTSIDE_TRANSFER_CALENDAR'
        # Older clients expect the original composite rejection code.
        if error and profile['version'] not in ('sepah-demo-v1', 'sepah-demo-v2'):
            error = 'SIMULATOR_LIMIT_OR_CALENDAR' if incoming_ok else 'DESTINATION_INCOMING_COUNT_LIMIT'
        return dict(rule=rule, fee=fee, daily_remaining=daily_remaining,
                    monthly_remaining=monthly_remaining, eligible=error is None, error=error)

    def total_spent(self,s,national,source,kind):
        profile=self.transfer_profile()
        if profile:
            used,reserved=self._period_used(s,national,kind=kind,source=source,period='day')
            return used+reserved
        today=self._tehran().date().isoformat()
        return sum(t['amount'] for t in s['transactions'].values() if t['owner']==national and
                   t['source']==source and t['kind']==kind and self._tehran(t.get('timestamp',0)).date().isoformat()==today)

    def check_debit(self,s,national,source,value,kind,fee=0,exclude_pending=None,card_ref=None,exclude_payment_id=None):
        d,_,_=self.account(s,source,national)
        profile=self.transfer_profile()
        require(d['availableBalance']>=value+fee,'موجودی کافی برای مبلغ و کارمزد کافی نیست')
        if profile:
            reserved_balance=sum(int(q.get('amount',0))+int(q.get('fee',0)) for tracker,q in s['pending'].items()
                if tracker!=exclude_pending and self._pending_owner(s,q)==national and q.get('source')==d['depositNumber']
                and (card_ref is None or q.get('sourceCard')==card_ref)
                and not q.get('result') and q.get('expires',0)>now() and q.get('state') in ('inquiry','confirmed'))
            if kind=='card':
                _,card_reserved=self._period_used(s,national,kind='card',source=d['depositNumber'],
                    period='day',card_ref=card_ref,exclude_payment_id=exclude_payment_id)
                # Payment reservations are already included in the card rail's
                # daily/monthly remaining; add them to the available-balance hold.
                for payment_id,payment in s.get('payments',{}).items():
                    if payment_id==exclude_payment_id or payment.get('result') or payment.get('expires',0)<=now():continue
                    ref=s.get('references',{}).get(payment.get('code'))
                    if ref and ref.get('source')==card_ref and ref.get('group')==payment.get('group'):
                        reserved_balance+=int(payment.get('amount',0))+int(payment.get('fee',0))
            require(d['availableBalance']>=reserved_balance+value+fee,'موجودی پس از احتساب درخواست‌های معلق کافی نیست')
            if kind in profile['rails']:
                rule,daily_remaining,monthly_remaining=self._rail_usage(s,national,d['depositNumber'],kind,profile,
                    exclude_pending,card_ref,exclude_payment_id)
                require(value>=rule['min_irr'] and value<=rule['max_irr'],'حداقل یا حداکثر مبلغ این روش رعایت نشده است')
                require(value+fee<=daily_remaining and value+fee<=monthly_remaining,
                        'سهمیه روزانه، ماهانه یا مشترک شبیه‌ساز کافی نیست')
                require(self._schedule_allowed(kind,profile),'زمان یا تقویم روش انتقال در پروفایل آزمایشی مجاز نیست')
            else:
                require(self.total_spent(s,national,d['depositNumber'],kind)+value<=DEMO_LIMIT,'سقف آزمایشی بدهکارکردن حساب رعایت نشده است')
        else:
            require(self.total_spent(s,national,d['depositNumber'],kind)+value<=DEMO_LIMIT,'سقف آزمایشی انتقال رعایت نشده است')
        return d

    def record_payment(self,s,national,source,destination,value,kind,description='',tracker=None,transfer_id=None,pay_id='',fee=0,source_card=None,exclude_payment_id=None):
        # Caller validates all prerequisites BEFORE this method. Mutations and ledger are atomic.
        src=self.check_debit(s,national,source,value,kind,fee=fee,exclude_pending=tracker,
            card_ref=source_card,exclude_payment_id=exclude_payment_id)
        profile=self.transfer_profile()
        if profile and kind=='pol' and destination:
            used,reserved=self._incoming_pol_count(s,destination)
            if tracker and tracker in s['pending'] and s['pending'][tracker].get('kind')=='pol':
                reserved=max(0,reserved-1)
            require(used+reserved<int(profile['rails']['pol'].get('incoming_count_daily',10**9)),
                    'سقف تعداد دریافتی روزانه پل برای مقصد آزمایشی تکمیل شده است')
        dest=None;dest_owner=None
        if destination:
            dest,dest_owner,_=self.account(s,destination,allow_external=True)
            require(src['depositNumber']!=dest['depositNumber'],'مبدأ و مقصد یکسان است')
        tid=self.new_id(s);tracker=tracker or token();stamp=now()
        debit=value+fee
        src['balance']-=debit;src['availableBalance']-=debit
        if dest:dest['balance']+=value;dest['availableBalance']+=value
        record={'id':tid,'owner':national,'source':src['depositNumber'],'destination':dest['depositNumber'] if dest else '',
            'sourceIban':src['depositIban'],'destinationIban':dest['depositIban'] if dest else '',
            'amount':value,'fee':fee,'debitAmount':debit,'kind':kind,'sourceCard':source_card or '',
            'tracker':tracker,'created':iso(stamp),'timestamp':stamp,
            'description':description,'payId':pay_id,'transfer_id':transfer_id or tid}
        s['transactions'][str(tid)]=record
        self._append_ledger(s,record,src,dest,dest_owner)
        return record

    @staticmethod
    def _append_ledger(s,record,src,dest,dest_owner):
        s['ledger'].append({'owner':record['owner'],'account':src['depositNumber'],'credit':False,
            'balance':src['balance'],**record})
        if dest:s['ledger'].append({**record,'owner':dest_owner,'account':dest['depositNumber'],
            'credit':True,'balance':dest['balance']})

    def _issue_login_grant(self, s, u, session):
        end=now()+self.settings.bank_session_ttl_seconds
        for item in s['sessions'].values():
            if item['group']==session['group']:item['bank_until']=end
        raw=token();s['sessions'][digest(raw)]={**session,'bank_until':end,'expires':end}
        return {'accessToken':raw,'refreshToken':token(),'biometricToken':None,'statusCode':0,
                'isBankCustomer':True,'bankCustomerNumber':u['id'],'hasTwoFactorAuthentication':False}

    def dispatch(self,op,p,s,u,national,session,installment_guard=None,tracking=None):
        if OPERATIONS[op].get('introduced_in') == '2.2.0':
            from .sim_v22 import dispatch
            return dispatch(self, op, p, s, u, national, session)
        if OPERATIONS[op].get('introduced_in') == '2.1.0':
            from .sim_v21 import dispatch
            return dispatch(self, op, p, s, u, national, session, tracking=tracking)
        if op=='login_um':
            if 'mobileNumber' in p:
                require(self.settings.allow_mobile_login,'قرارداد ورود فقط با موبایل تأیید نشده است؛ از نام کاربری و رمز استفاده کنید')
                if p['mobileNumber']!=u['mobileNumber']:raise denied()
            elif p['userName']!=u['userName'] or not password_matches(p['password'],u['password_hash']):raise denied()
            return self._issue_login_grant(s, u, session)
        if op in ('send_username_change_otp','send_password_change_otp','send_deactivation_otp'):
            if op=='send_deactivation_otp' and p['mobileNumber']!=u['mobileNumber']:raise denied()
            purpose={'send_username_change_otp':'username','send_password_change_otp':'password','send_deactivation_otp':'deactive'}[op]
            self.issue_otp(s,session,purpose);return {}
        if op in ('verify_username_change_otp','verify_password_change_otp'):
            purpose='username' if op=='verify_username_change_otp' else 'password'
            self.verify_otp(s,session,purpose,p['otpCode'])
            raw=token();s['verified'][digest(raw)]={'group':session['group'],'purpose':purpose,'expires':now()+120,'used':False}
            return {'token':raw}
        if op=='verify_deactivation_otp':
            self.verify_otp(s,session,'deactive',p['otpCode']);u['active']=False
            for item in s['sessions'].values():
                if item['owner']==national:item['bank_until']=0
            return {}
        if op=='get_deactivation_agreements':return 'مقررات نمونه شبیه‌ساز؛ این متن مقررات واقعی بانک نیست.'
        if op in ('change_username','change_password'):
            if op=='change_password' and self.settings.password_profile=='unconfirmed':
                raise BankError('تعارض مستند تغییر رمز: نام فیلدها باید توسط بانک تأیید شود (PASSWORD_FIELDS_COPIED)',409,409)
            self.verified_token(s,session,'username' if op=='change_username' else 'password',p['token'])
            require(bool(p['newUsername']),'مقدار جدید خالی است')
            if op=='change_username':
                require(p['currentUsername']==u['userName'],'نام کاربری فعلی درست نیست')
                require(not any(x['userName']==p['newUsername'] for x in s['users'].values()),'نام کاربری در شبیه‌ساز تکراری است')
                u['userName']=p['newUsername']
            else:
                require(password_matches(p['currentUsername'],u['password_hash']),'رمز فعلی درست نیست')
                u['password_hash']=password_hash(p['newUsername'])
            return {'message':'با موفقیت انجام شد','success':True}
        if op=='get_customer_deposits':return {'items':u['deposits']}
        if op=='get_my_cards':return {'items':[{k:v for k,v in c.items() if not k.startswith('_')} for c in u['cards']]}
        if op=='get_customer_info':
            return self.shape(op,**u['customerInfo'],nationalCode=national,cellphoneNumber=u['mobileNumber'],cellphoneNo=u['mobileNumber'])
        if op=='convert_card_number_to_iban':
            pan=external.normalize(p['cardNumber'])
            # Legacy fixture identifiers remain usable at this simulator
            # contract. The conversational adapter validates real PAN shape
            # and checksum before querying; this endpoint only looks up an
            # existing mapping and never materializes/derives an IBAN.
            c,_,_=self.card(s,pan,allow_external=True);d,_,_=self.account(s,c['depositNumber'],allow_external=True)
            require(not d.get('_external_kind'),'برای کارت مقصد بیرونی، تبدیل واقعی به حساب یا شبا در شبیه‌ساز موجود نیست')
            return {'depositNumber':d['depositNumber'],'iban':d['depositIban']}
        if op=='get_categorized_transaction_report':return self.statement(p,s,national)
        if op=='get_transfer_deposit_and_card_list':
            self.card(s,p['pan'],national)
            items=[]
            for d in u['deposits']:
                c=next((c for c in u['cards'] if c['depositNumber']==d['depositNumber']),None)
                items.append({**d,'currency':'IRR','openingDateSecond':0,'cardNumber':c['cardNumber'] if c else '',
                    'cardExpireYear':c['_expireYear'] if c else '', 'cardExpireMonth':c['_expireMonth'] if c else '',
                    'cardTypeResponse':None,'mobileTransfer':bool(u.get('_v21',{}).get('mobile_transfer') and u['_v21']['mobile_transfer']['depositNumber']==d['depositNumber'] and u['_v21']['mobile_transfer']['active']),'depositStatus':None,'depositStatusPersian':'آزمایشی',
                    'cardStatus':None,'cardStatusPersian':'آزمایشی','depositGroup':None,'depositGroupPersian':'آزمایشی'})
            return {'omidCardTypeId':0,'openAccountDepositCode':0,'depositItems':items}
        if op=='get_transfer_limits':
            d,_,_=self.account(s,p['sourceDepositNumber'],national)
            profile=self.transfer_profile()
            if profile is None:
                return {'items':[{'transferTime':0,'minTransfer':1,'maxTransfer':DEMO_LIMIT,
                    'transferLimitToday':max(0,DEMO_LIMIT-self.total_spent(s,national,d['depositNumber'],kind)),
                    'transferType':type_id,'transferTitle':title,'transferLimitMonthly':DEMO_LIMIT,
                    'transferLimitMonthlyToOwn':DEMO_LIMIT}
                    for kind,type_id,title in [(k,v,TITLES[k]) for k,v in TYPE_IDS.items()]]}
            items=[]
            bookings = s['transactions']
            at = bookings.at if isinstance(bookings, QuotaBookings) else now()
            shared={period:self._period_used(s,national,period=period,at=at) for period in ('day','month')}
            for kind,type_id in TYPE_IDS.items():
                rule,daily,monthly=self._rail_usage(s,national,d['depositNumber'],kind,profile,shared=shared,at=at)
                items.append({'transferTime':0,'minTransfer':int(rule['min_irr']),
                    'maxTransfer':int(rule['max_irr']),'transferLimitToday':daily,
                    'transferType':type_id,'transferTitle':TITLES[kind],
                    'transferLimitMonthly':monthly,
                    'transferLimitMonthlyToOwn':monthly if kind=='own' else None})
            return {'items':items}
        if op=='validate_smart_transfer':
            src,_,_=self.account(s,p['sourceDepositNumber'],national)
            dest,dest_owner,dest_user,c=self.destination(s,p['destinationNumber']);value=amount(p['amount'])
            same=national==dest_owner
            profile=self.transfer_profile()
            if profile is None:
                items=[]
                for kind,type_id in TYPE_IDS.items():
                    active=value<=src['availableBalance'] and value<=DEMO_LIMIT and ((kind=='own')==same if kind=='own' else True)
                    active=active and external.rail_allowed(dest,kind)
                    ref=token()
                    if c:
                        source_card=next((x for x in u['cards'] if x['depositNumber']==src['depositNumber']),None)
                        if source_card:s['references'][ref]={'group':session['group'],'source':source_card['cardNumber'],'destination':c['cardNumber'],'expires':now()+300}
                    items.append({'transferTime':0,'minTransfer':1,'maxTransfer':DEMO_LIMIT,'wage':0,'isActive':active,
                        'transferLimitToday':max(0,DEMO_LIMIT-self.total_spent(s,national,src['depositNumber'],kind)),
                        'errorMessage':None if active else 'محدودیت شبیه‌ساز','transferType':type_id,'transferTitle':TITLES[kind],
                        'hasReason':True,'referenceNumber':ref,'receiverFirstName':dest_user['customerInfo']['firstName'],
                        'receiverLastName':dest_user['customerInfo']['lastName'],'destinationCardInfo':dest_user['customerInfo']['customerFullName']})
            else:
                items=[]
                source_card=next((x for x in u['cards'] if x['depositNumber']==src['depositNumber'] and x['state']==1),None)
                bookings = s['transactions']
                at = bookings.at if isinstance(bookings, QuotaBookings) else now()
                shared={period:self._period_used(s,national,period=period,at=at) for period in ('day','month')}
                for kind,type_id in TYPE_IDS.items():
                    quote=self._synthetic_quote(s,national,src['depositNumber'],dest['depositNumber'],kind,value,profile,
                        card_ref=source_card['cardNumber'] if source_card and kind=='card' else None,shared=shared,at=at)
                    compatible=((kind=='own')==same) if kind=='own' else True
                    compatible=compatible and external.rail_allowed(dest,kind)
                    if kind=='own' and not same:compatible=False
                    active=bool(quote['eligible'] and compatible)
                    ref=token()
                    if c:
                        source_card=next((x for x in u['cards'] if x['depositNumber']==src['depositNumber']),None)
                        if source_card:s['references'][ref]={'group':session['group'],'source':source_card['cardNumber'],'destination':c['cardNumber'],'expires':now()+300}
                    items.append({'transferTime':0,'minTransfer':quote['rule']['min_irr'],
                        'maxTransfer':quote['rule']['max_irr'],'wage':quote['fee'],'isActive':active,
                        'transferLimitToday':quote['daily_remaining'],'errorMessage':None if active else quote['error'],
                        'transferType':type_id,'transferTitle':TITLES[kind],'hasReason':True,
                        'referenceNumber':ref,'receiverFirstName':dest_user['customerInfo']['firstName'],
                        'receiverLastName':dest_user['customerInfo']['lastName'],
                        'destinationCardInfo':dest_user['customerInfo']['customerFullName']})
            return {'receiverFirstName':dest_user['customerInfo']['firstName'],'receiverLastName':dest_user['customerInfo']['lastName'],
                'receiverDepositNumber':external.public_account_number(dest),'mySelf':same,
                'depositWithdrawableAmount':src['availableBalance'],'items':items,
                'destinationCardInfo':dest_user['customerInfo']['customerFullName'],'destinationInfoSaved':False,
                'receiverIbanNumber':dest['depositIban'],'receiverCardNumber':c['cardNumber'] if c else None}
        if op=='inquiry_destination_card':
            self.card(s,p['pan'],national);dest,_,dest_u=self.destination_card(s,p['destinationPan']);ref=token()
            s['references'][ref]={'group':session['group'],'source':p['pan'],'destination':dest['cardNumber'],'expires':now()+300}
            return {'destinationCardInfo':dest_u['customerInfo']['customerFullName'],'referenceNumber':ref}
        if op=='get_withdraw_payment_token':
            value=amount(p['amount']);ref=s['references'].get(p['code'])
            require(ref and ref['group']==session['group'] and ref['expires']>now(),'کد استعلام قبلی معتبر نیست')
            raw=token();end=now()+120
            profile=self.transfer_profile()
            fee=self._synthetic_fee('card',profile) if profile else 0
            s['payments'][digest(raw)]={'group':session['group'],'amount':value,'fee':fee,
                'serviceId':p['serviceId'],'code':p['code'],'created':now(),'expires':end,'result':None}
            return {'transactionToken':raw,'serviceId':p['serviceId'],'productId':0,'amount':value,'expTime':end}
        if op in ('send_harim_otp','send_smart_harim_otp'):
            self.card(s,p['pan'],national);dest,_,_=self.destination_card(s,p['destinationPan']);value=amount(p['amount'])
            require(p['otpActionType']==46,'برای کارت به کارت otpActionType باید 46 باشد')
            purpose=f"card:{p['pan']}:{dest['cardNumber']}:{value}"
            self.issue_otp(s,session,purpose);return None
        if op in ('card_transfer','smart_card_transfer'):return self.card_transfer(op,p,s,national,session,u)
        if op=='get_transaction_detail':
            t=s['transactions'].get(str(p['transactionId']))
            # A recipient can read the receipt of their own authenticated
            # ledger credit, but cannot enumerate another customer's records.
            owned=t and (t['owner']==national or any(row['id']==t['id'] and row['owner']==national for row in s['ledger']))
            if not owned:raise denied()
            return {'items':[{'key':k,'translateKey':label,'value':v,'dataType':typ} for k,label,v,typ in [
                ('transactionId','شناسه تراکنش',str(t['id']),1),('amount','مبلغ',t['amount'],4),
                ('dateTime','زمان',t['created'],2),('success','موفق',True,3),('tracker','رهگیری',t['tracker'],1)]]}
        if op=='get_transfer_transaction':
            t=next((t for t in s['transactions'].values() if t['transfer_id']==p['id'] and t['kind'] in TYPE_IDS),None)
            if not t or t['owner']!=national:raise denied()
            dest_u=self.account(s,t['destination'],allow_external=True)[2] if t['destination'] else u
            return self.shape(op,id=t['transfer_id'],userId=u['id'],tracker=t['tracker'],amount=t['amount'],
                destinationIban=t['destinationIban'],sourceIban=t['sourceIban'],destinationDescription=t['description'],
                recieverName=dest_u['customerInfo']['firstName'],recieverLastName=dest_u['customerInfo']['lastName'],
                createDateTime=t['created'],timeStamp=t['timestamp'],date=t['created'][:10],description=t['description'],
                transactionId=str(t['id']),status=True,type=TYPE_IDS[t['kind']],uncertain=False,payId=t['payId'])
        if op=='transfer_to_other_step1':
            value=amount(p['amount']);profile=self.transfer_profile()
            fee=self._synthetic_fee('internal',profile) if profile else 0
            self.check_debit(s,national,p['sourceDepositNumber'],value,'internal',fee=fee)
            dest,other,du=self.destination_account(s,p['destinationDepositNumber'],'internal');require(other!=national,'برای حساب خود از TransferToOwn استفاده کنید')
            ident=self.new_id(s);tracker=token()
            s['pending'][tracker]={'owner':national,'group':session['group'],'kind':'internal','transfer_id':ident,'source':p['sourceDepositNumber'],
                'destination':dest['depositNumber'],'amount':value,'fee':fee,'created':now(),'description':p['sourceDescription'],'state':'inquiry',
                'expires':now()+300,'result':None,'pay_id':''}
            return {**p,'senderFullName':u['customerInfo']['customerFullName'],'recieverName':du['customerInfo']['firstName'],
                    'recieverLastName':du['customerInfo']['lastName'],'transactionTransferId':ident}
        if op=='transfer_to_other_step2':
            tracker=next((key for key,q in s['pending'].items() if q['transfer_id']==p['transactionTransferId']),None)
            q=self.scoped_pending(s,session,tracker,'internal')
            require(q['state'] in ('inquiry','confirmed'),'مرحله انتقال معتبر نیست')
            if q['state']=='inquiry':self.issue_otp(s,session,tracker)
            q['state']='confirmed';return {'tracker':tracker}
        if op in ('satna','paya','pol'):
            value=amount(p['amount']);profile=self.transfer_profile()
            fee=self._synthetic_fee(op,profile) if profile else 0
            self.check_debit(s,national,p['sourceDepNum'],value,op,fee=fee)
            dest,_,_=self.destination_account(s,p['destinationDepNum'],op)
            if profile and op=='pol':
                used,reserved=self._incoming_pol_count(s,dest['depositNumber'])
                require(used+reserved<int(profile['rails']['pol'].get('incoming_count_daily',10**9)),
                        'سقف تعداد دریافتی روزانه پل برای مقصد آزمایشی تکمیل شده است')
            tracker=token();s['pending'][tracker]={'owner':national,'group':session['group'],'kind':op,'transfer_id':self.new_id(s),
                'source':p['sourceDepNum'],'destination':dest['depositNumber'],'amount':value,'fee':fee,'created':now(),
                'description':p['description'],'state':'confirmed','expires':now()+300,'result':None,'pay_id':p['transactionBillNumber']}
            self.issue_otp(s,session,tracker);return {'tracker':tracker}
        if op in ('transfer_to_other_step3','approve_satna','approve_paya','approve_pol'):
            kind='internal' if op=='transfer_to_other_step3' else op.removeprefix('approve_')
            q=self.scoped_pending(s,session,p['tracker'],kind)
            signature=digest(json.dumps(p,sort_keys=True,separators=(',',':')))
            if q.get('result'):
                require(q['signature']==signature,'رهگیری قبلاً با ورودی متفاوت مصرف شده است');return q['result']
            require(q['state']=='confirmed','ترتیب مراحل انتقال رعایت نشده است')
            self.check_debit(s,national,q['source'],q['amount'],kind,fee=int(q.get('fee',0)),exclude_pending=p['tracker'])
            self.verify_otp(s,session,p['tracker'],p['otp'])
            t=self.record_payment(s,national,q['source'],q['destination'],q['amount'],kind,q['description'],
                p['tracker'],q['transfer_id'],q['pay_id'],fee=int(q.get('fee',0)))
            q['result']=({'transactionTransferId':q['transfer_id'],'transactionId':str(t['id']),'transactionCode':t['tracker']}
                         if kind=='internal' else {'transactionId':t['id'],'inquiry':False})
            q['state']='applied';q['signature']=signature;return q['result']
        if op=='transfer_to_own':
            self.account(s,p['destinationAccount'],national)
            profile=self.transfer_profile();fee=self._synthetic_fee('own',profile) if profile else 0
            t=self.record_payment(s,national,p['sourceAccount'],p['destinationAccount'],amount(p['amount']),'own',p['sourceComment'],fee=fee)
            return {'transactionId':str(t['id']),'refranceNumber':t['tracker'],'destinationIban':t['destinationIban'],
                    'sourceIban':t['sourceIban'],'transactionTransferId':t['transfer_id']}
        if op in ('get_loan_list','get_installments','pay_installment','get_loan_owner_info','set_loan_auto_payment','get_loan_detail',
                  'add_installment_payment_other','get_installments_others','delete_installments_other','update_installments_other'):
            return self.installments(op,p,s,u,national,session,installment_guard=installment_guard)
        raise RuntimeError(f'Missing implementation: {op}')

    def card_transfer(self,op,p,s,national,session,u):
        source=p.get('pan',p.get('sourceCardNumber'));destination=p.get('destinationPan',p.get('destinationCardNumber'))
        c,_,_=self.card(s,source,national);dest,_,_=self.destination_card(s,destination);destination=dest['cardNumber'];value=amount(p['amount'])
        q=s['payments'].get(digest(p['transactionToken']));require(q and q['group']==session['group'],'توکن پرداخت معتبر نیست')
        signature=digest(json.dumps(p,sort_keys=True,separators=(',',':')))
        if q['result']:
            require(q['signature']==signature,'توکن پرداخت قبلاً با ورودی دیگری مصرف شده است');return q['result']
        require(not c.get('_temporary_blocked', False) and c['state'] == 1, 'کارت مبدأ فعال نیست')
        require(q['expires']>now() and q['amount']==value and q['serviceId']==p['serviceId'] and q['code']==p['referenceNumber'],
                'پارامترهای پرداخت با توکن مطابقت ندارند')
        ref=s['references'].get(q['code'])
        require(ref and ref['group']==session['group'] and ref['source']==source and ref['destination']==destination,'مقصد با استعلام مطابقت ندارد')
        require(c['expireDate'] > now(), 'تاریخ اعتبار کارت مبدأ گذشته است')
        require(password_matches(p['cvv2'],c['_cvv_hash']) and p['expireYear']==c['_expireYear'] and p['expireMonth']==c['_expireMonth'],
                'اطلاعات امنیتی کارت در شبیه‌ساز معتبر نیست')
        profile=self.transfer_profile();fee=self._synthetic_fee('card',profile) if profile else 0
        payment_id=digest(p['transactionToken'])
        self.check_debit(s,national,c['depositNumber'],value,'card',fee=fee,card_ref=c['cardNumber'],
            exclude_payment_id=payment_id)
        self.verify_otp(s,session,f'card:{source}:{destination}:{value}',p['pin'])
        t=self.record_payment(s,national,c['depositNumber'],dest['depositNumber'],value,'card',
            p.get('description',''),fee=fee,source_card=c['cardNumber'],exclude_payment_id=payment_id)
        if p['saveDestinationCard']:u['saved_cards'][destination]=p.get('destinationCardName','')
        q['result']={'transactionId':t['id'],'tracker':t['tracker']};q['signature']=signature;return q['result']

    def installments(self,op,p,s,u,national,session,installment_guard=None):
        if op=='get_loan_list':
            items=[]
            metadata = u.get('_fixture', {}).get('loans', {})
            for number,loan in u['loans'].items():
                unpaid=sum(row['unpaidAmount'] for row in loan['rows'])
                if p['loanStateTypes']==2 and unpaid>0:continue
                if p['loanStateTypes']==3 and unpaid==0:continue
                base=default_value(OPERATIONS[op]['data_schema']['properties']['loanListBeans']['anyOf'][0]['items'])
                base.update({'cbLoanNumber':number,'loanNumber':number,'amount':loan['amount'],'currency':'IRR','states':1 if unpaid else 2,
                    'type':1,'loanRemainder':unpaid,
                    'LoanTypeTitle':metadata.get(number, {}).get('productName') or 'تسهیلات مصنوعی',
                    'LoanStateTitle':'تسویه‌شده' if unpaid==0 else 'تسویه‌نشده',
                    'isActiveInstallmentsAutoPayment':loan['auto'],'payNumber':len(loan['rows'])})
                items.append(base)
            selected,_=paged(items,p);return {'loanListBeans':selected,'totalRecord':len(items)}
        if op=='add_installment_payment_other':
            number=p.get('loanNumber');require(number,'شماره تسهیلات لازم است');self.loan(s,number)
            require(not any(x['loanNumber']==number for x in u['saved_loans'].values()),'شماره تسهیلات قبلاً ذخیره شده است')
            ident=self.new_id(s);r={'installmentsOtherId':ident,'title':p.get('title'),'loanNumber':number}
            u['saved_loans'][str(ident)]=r;return r
        if op=='get_installments_others':return {'items':list(u['saved_loans'].values())}
        if op in ('delete_installments_other','update_installments_other'):
            r=u['saved_loans'].get(str(p['installmentsOtherId']))
            if r is None:raise denied()
            if op=='delete_installments_other':del u['saved_loans'][str(p['installmentsOtherId'])];return None
            if 'title' in p:r['title']=p['title']
            return r
        owner_scope=None if op in ('get_loan_owner_info','pay_installment') else national
        loan,loan_owner,owner_user=self.loan(s,p['loanNumber'],owner_scope,allow_saved=op!='set_loan_auto_payment')
        if op=='get_loan_owner_info':
            info=owner_user['customerInfo']
            return {'loanNumber':p['loanNumber'],'cif':str(owner_user['id']),'customerFatherName':info.get('fatherName'),
                    'birthDate':0,'customerCode':str(owner_user['id']),'customerName':info['customerFullName'],'ssn':loan_owner,'legal':False}
        if op=='get_loan_detail':return {'depositNumber':loan['depositNumber'],'loanNumber':p['loanNumber']}
        if op=='set_loan_auto_payment':
            self.account(s,p['depositNumber'],national);loan['auto']=True;loan['depositNumber']=p['depositNumber']
            return {'depositNumber':p['depositNumber'],'loanNumber':p['loanNumber']}
        if op=='get_installments':
            from .installment_schedule import maturity_totals
            rows=loan['rows'];unpaid=[r for r in rows if r['unpaidAmount']>0];paid=[r for r in rows if r['unpaidAmount']==0]
            selected={1:rows,2:paid,3:unpaid}[p['installmentType']];shown,_=paged(selected,p)
            matured_count,matured_amount=((0,0) if not unpaid else
                maturity_totals(s,loan_owner,p['loanNumber'],self._tehran().date()))
            return {'cbLoanNumber':p['loanNumber'],'totalRecord':len(selected),'penalty':0,'amount':loan['amount'],'state':1 if unpaid else 2,
                'currency':'IRR','discount':0,'countOfPaid':len(paid),'countOfUnpaid':len(unpaid),'countOfMaturedUnpaid':matured_count,
                'totalPaidAmount':sum(r['payedAmount'] for r in rows),'totalUnpaidAmount':sum(r['unpaidAmount'] for r in rows),
                'totalMaturedUnpaidAmount':matured_amount,'automaticPaymentAccountNumber':loan['depositNumber'] if loan['auto'] else None,'loanRows':shown}
        if op=='pay_installment':
            if bool(p['isOtherInstallment'])!=(loan_owner!=national):raise denied()
            value=amount(p['amount']);require(value<=sum(r['unpaidAmount'] for r in loan['rows']),'مبلغ بیشتر از مانده تسهیلات است')
            target = None
            if installment_guard is not None:
                from .installment_schedule import validate_guard, allocation_evidence
                target = validate_guard(s,national,p,installment_guard)
            t=self.record_payment(s,national,p['depositNumber'],None,value,'installment',p['additionalDescription'])
            if target is not None:
                position = (target['row_position'] if installment_guard['mode'] == 'EXACT_SNAPSHOT_ROW'
                    else target['sequence'])
                row = loan['rows'][position-1]
                row['unpaidAmount']-=value;row['payedAmount']+=value
                row['payDate']=iso();row['payStatus']=1 if row['unpaidAmount']==0 else 2
                t['installment_allocation'] = allocation_evidence(s,national,p,installment_guard,target)
            else:
                left=value
                for row in loan['rows']:
                    part=min(left,row['unpaidAmount']);left-=part;row['unpaidAmount']-=part;row['payedAmount']+=part
                    if part:row['payDate']=iso();row['payStatus']=1 if row['unpaidAmount']==0 else 2
            if p['saveLoanNumber'] and loan_owner!=national and not any(x['loanNumber']==p['loanNumber'] for x in u['saved_loans'].values()):
                ident=self.new_id(s);u['saved_loans'][str(ident)]={'installmentsOtherId':ident,'title':owner_user['customerInfo']['customerFullName'],'loanNumber':p['loanNumber']}
            return {'transactionId':t['id']}
        raise RuntimeError('Missing installment implementation')

    def statement_party(self, state, number):
        if not number:
            return None, None, None
        external_account = external.lookup_account(state, number)
        if external_account:
            account, _, customer = external_account
            public_number = external.public_account_number(account) or account.get('depositIban') or None
        else:
            try:
                account, _, customer = self.account(state, number)
            except BankError:
                return number, None, None
            public_number = account['depositNumber']
        cards = [card['cardNumber'] for card in customer['cards'] if card['depositNumber'] == account['depositNumber']]
        return public_number, cards[0] if len(cards) == 1 else None, customer['customerInfo']['customerFullName']

    def statement(self,p,s,national):
        self.account(s,p['depositNumber'],national)
        require(p['actionType'] is None or type(p['actionType']) is int and p['actionType'] in (0,1),
                'قرارداد actionType شیء در مستند کامل نیست؛ شبیه‌ساز فقط null یا 0/1 را تفسیر می‌کند')
        require(p['preDefinedDateSearch'] is None,'معنای preDefinedDateSearch در مستند مشخص نیست؛ بازه عددی ارسال کنید')
        frm=p['fromDate'];to=p['toDate']
        require(type(frm) in (int,float) and type(to) in (int,float) and
                0<=frm<2**63 and 0<=to<2**63 and int(frm)==frm and int(to)==to and
                (not frm or not to or frm<=to),'بازه زمانی باید ثانیهٔ صحیح یونیکس با شروع پیش از پایان باشد')
        ledger = s['ledger']
        if isinstance(ledger, StatementLedger):
            offset, size = page_bounds(p)
            page, more = ledger.page(national, p, offset, size)
        else:
            matching=[]
            for r in s['ledger']:
                if r['owner']!=national or r['account']!=p['depositNumber']:continue
                if frm and r['timestamp']<frm or to and r['timestamp']>to:continue
                if p['actionType'] is not None and p['actionType']!=(0 if r['credit'] else 1):continue
                if p['payId'] and r['payId']!=p['payId']:continue
                if p['description'] and p['description'] not in r['description']:continue
                matching.append(r)
            matching.sort(key=lambda row: (row['timestamp'], row['id']), reverse=True)
            page, more = paged(matching, p)
        item_schema=OPERATIONS['get_categorized_transaction_report']['data_schema']['properties']['items']['anyOf'][0]['items']
        rows = []
        for r in page:
            value=default_value(item_schema)
            source, source_card, source_name = self.statement_party(s, r['source'])
            dest, dest_card, dest_name = self.statement_party(s, r['destination'])
            side = 'source' if r['credit'] else 'destination'
            side_number, side_card, side_name = ((source, r.get('sourceCard') or source_card, source_name)
                                                  if r['credit'] else (dest, dest_card, dest_name))
            bank_name = s.get(demo_identity.STATE_KEY, {}).get('bankNames', {}).get(r[side])
            # A debit posting includes the fee already deducted from the source
            # balance. The recipient is credited only the transferred principal.
            # Older persisted rows can predate the explicit debitAmount field.
            debit=r.get('debitAmount',r['amount']+r.get('fee',0))
            value.update({'balanceAmount':str(r['balance']),'bed':str(0 if r['credit'] else debit),
                'bes':str(r['amount'] if r['credit'] else 0),'transactionDate':r['created'][:10],'transactionTime':r['created'][11:19],
                'docNumber':str(r['id']),'optionalDescription':r['description'],'pursuitNumber':r['tracker'],'rrn':r['tracker'],
                'sideAccountNumber':side_number,'sideCardNumber':side_card if r['kind'] == 'card' else None,
                'sideName':side_name or r.get('demoParty'),'bankName':bank_name,
                'transactionSideDestDepositNum':dest,'transactionSideSrcDepositNum':source,
                'destDepositNumber':dest,'eventTypeName':r['kind'],'transferMoneyBillNumber':r['payId']})
            rows.append(value)
        return {'items':rows,'hasMoreItem':more,'currency':'IRR','depositNumber':p['depositNumber'],'fromDate':int(frm),'toDate':int(to),
            'actionType':p['actionType'] if p['actionType'] is not None else 0,'payId':p['payId'],'description':p['description'],
            'maxTimeFrameLimit':0,'billItemShareText':None,'preDefinedDateSearch':{'title':None,'value':0}}
