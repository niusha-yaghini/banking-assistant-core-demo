"""Live authorized views and historical financial summaries."""
from app.v3.domain.calendar import jalali_display
from app.v3.domain.financial.contracts import Plan
from app.v3.domain.financial.policy import PENDING, TERMINAL
from . import installment_funding, mock_otp
from .clock import now


def public(row,bank,state,*,include_challenge=True,include_step=True):
    live=row['status']=='AWAITING_CONFIRMATION' and row['generation']==bank['generation'] and row['bank_revision']==bank['bank_revision'] and row['state_version']==state.version and not state.active_run_ref and row['expires_at']>now()
    # Never return challenges in snapshots, list or audit; only scoped live GET/event responses.
    result={k:row[k] for k in ('operation_id','revision','status','plan','quote','expires_at','receipt','error_code')}
    result.update(expected_version=state.version,confirmable=bool(live),synthetic=True,
                  needs_revision=row['status'] in PENDING and (row['bank_revision']!=bank['bank_revision'] or row['state_version']!=state.version or row['expires_at']<=now()),
                  generation_valid=row['generation']==bank['generation'])
    if (include_step and row['status']=='WAITING_INPUT' and result['generation_valid'] and row['plan']['kind'] in ('TRANSFER','PAY_INSTALLMENT') and not state.active_run_ref):
        from .stateful import next_step
        result['next_step']=next_step(row['plan'],bank['data'],bank['workflow_data'],state.customer_id,error=row.get('error_code'))
        if row['plan']['kind']=='TRANSFER':
            from .stateful import transfer_context
            result['draft_labels']=transfer_context(row,bank,state.customer_id)
    if (include_step and row['status'] in PENDING and result['generation_valid']
            and row['plan']['kind'] in ('TRANSFER','PAY_INSTALLMENT') and not state.active_run_ref):
        from .edit_controls import edit_controls
        result['edit_controls']=edit_controls(row['plan'],bank['data'],bank['workflow_data'],state.customer_id)
        if row['plan'].get('member_condition'): result['edit_controls']=[]
        if row['plan'].get('balance_condition'):
            result['edit_controls']=[c for c in result['edit_controls'] if c['slot'] not in ('source_account_id','source_card_id','amount','unit','transfer_method')]
    payment=installment_funding.payment_for(row.get('sequence_tail'))
    if include_step and payment and row['status'] in PENDING and result['generation_valid'] and not state.active_run_ref:
        info,reason=installment_funding.details(Plan.model_validate(row['plan']),payment,bank,state.customer_id)
        result['funding_summary']=info
        if reason: result['next_step']=installment_funding.recovery(Plan.model_validate(row['plan']),payment,bank,state.customer_id,reason)
        if 'edit_controls' in result:
            # Target, currency and shortfall are derived from the fixed payment dependency.
            result['edit_controls']=[c for c in result['edit_controls'] if c['slot'] not in ('amount','unit','destination','destination_card_id')]
            # A card may still be selected on the fixed destination account.
    if row['plan'].get('balance_condition'):
        c=row['quote'].get('balance_condition',{})
        result['goal_state']={'balance':'COMPLETED' if c else 'PENDING','condition':'MET' if c.get('matched') else 'NOT_MET' if c else 'PENDING',
            'preparation':row['status'],'execution':'COMPLETED' if row['status']=='SUCCEEDED' else 'SKIPPED' if row['status'] in TERMINAL else 'PENDING'}
    if row.get('sequence_tail'):
        from .ranked_installments import selection_view
        ranked=selection_view(row,bank,state.customer_id) if include_step and result['generation_valid'] and not state.active_run_ref and row['status']=='WAITING_INPUT' else None
        if ranked is not None and row['status']=='WAITING_INPUT':
            result['next_step']=ranked; result['edit_controls']=[]
        else: result['sequence_remaining']=len(row['sequence_tail'])
    if row.get('next_operation_id'): result['next_operation_id']=row['next_operation_id']
    if result.get('next_step') and row['expires_at']>now():
        from .fast_path import choice_token
        result['selection_token']=choice_token(row,result['next_step'])
    if live and include_challenge:
        result.update(digest=row['digest'],challenge=row['challenge'])
        if bank.get('remote'):
            result['otp_status']='NOT_ISSUED' if row['quote'].get('otp_required') else 'NOT_REQUIRED'
        else:
            result['otp_status']=mock_otp.state(row,now())
        if row.get('otp_expires_at'): result['otp_expires_at']=row['otp_expires_at']
    return result

def historical_summary(row):
    """Exact historical quote text; credentials/IDs/challenges are never embedded."""
    q=row['quote']
    if row['status']=='FAILED' and q.get('member_condition'):
        return 'شرط این مرحله برقرار نیست. این مرحله و مراحل بعدی اجرا نمی‌شوند. رسیدهای قبلی معتبرند.'
    if row['status']=='FAILED' and q.get('funds_condition'):
        c=q['funds_condition']
        return f"موجودی قابل برداشت {c['observed_rial']:,} ریال و مبلغ لازم {c['required_rial']:,} ریال است. این قسط پرداخت نشد."
    if row['status']=='FAILED' and not q.get('balance_condition'):
        if row.get('error_code')=='UNSUPPORTED_DESTINATION_REGISTRATION':
            return 'ثبت مستقل مقصد در این شبیه‌ساز پشتیبانی نمی‌شود.'
        return 'شرایط عملیات برقرار نیست. هیچ پرداختی انجام نشده است.'
    if q.get('balance_condition'):
        c=q['balance_condition']; symbol={'GT':'بیشتر از','GTE':'حداقل','LT':'کمتر از','LTE':'حداکثر','EQ':'برابر','NE':'نابرابر با'}[c['op']]
        msg=f"موجودی {c['account_label']}: {c['observed_rial']:,} ریال. شرط: {symbol} {c['amount_rial']:,} ریال. "
        if not c['matched']: return msg+'شرط برقرار نیست؛ انتقال انجام نمی‌شود.'
        if row['status']=='FAILED': return msg+'شرط برقرار است اما انتقال قابل آماده‌سازی نیست؛ هیچ انتقالی انجام نشده است.'
        return msg+'شرط برقرار است؛ انتقال در انتظار تکمیل و تأیید شماست. هنوز اجرا نشده است.'
    kinds={'TRANSFER':'انتقال وجه','PAY_INSTALLMENT':'پرداخت قسط','REGISTER_DESTINATION':'ثبت مقصد مصنوعی'}
    if row['plan']['kind']=='BATCH':
        if row['status']!='AWAITING_CONFIRMATION': return 'پیش‌نویس گروه نیاز به اصلاح دارد.'
        return f"پیش‌نمایش گروه شامل {len(q['items'])} عضو؛ مجموع برداشت برنامه‌ریزی‌شده {q['total_debit_rial']:,} ریال. ترتیب و شروط اعضا را بررسی کنید. هنوز اجرا نشده است."
    label=kinds[row['plan']['kind']]
    if installment_funding.payment_for(row.get('sequence_tail')) and row['status']!='AWAITING_CONFIRMATION':
        return 'عملیات اول از دو عملیات: تأمین کسری قسط. مبلغ از موجودی و مبلغ قسط محاسبه شده است؛ هنوز انتقال انجام نشده است.'
    if row['status']!='AWAITING_CONFIRMATION':
        if row['plan'].get('source_hint'): return 'مبدأ در میان حساب‌ها یا کارت‌های در اختیار شما نیست؛ انتقال از حساب شخص دیگر مجاز نیست.'
        return f'ابتدا {label} را تکمیل می‌کنیم.' if row.get('sequence_tail') else f'برای تکمیل {label}، اطلاعات باقی‌مانده را مشخص کنید.'
    amount=f"{q['amount_rial']:,} ریال"; fee=f"{q['fee_rial']:,} ریال"
    source=f"از {q['source_label']} " if q['source_label'] else ''
    due=f"، سررسید {jalali_display(q['installment_due_date'])}" if q['installment_due_date'] else ''
    return f"پیش‌نمایش {label} {source}به {q['target_label']}{due}؛ مبلغ {amount}، کارمزد {fee}. هنوز اجرا نشده است."


def terminal_summary(row):
    if row['status'] in ('UNKNOWN','DISPATCHING'):
        return 'نتیجه بانکی هنوز مشخص نیست. فقط وضعیت را استعلام کنید و درخواست را تکرار نکنید.'
    if row['plan']['kind']=='BATCH' and row['receipt'] is not None:
        r=row['receipt']; return f"نتیجه گروه: {r['executed_count']} عضو موفق، {r['skipped_count']} عضو رد شده به دلیل شرط. وضعیت {r['status']}. جزئیات اعضا در رسید قابل مشاهده است."
    if row['status']=='SUCCEEDED':
        receipt=row['receipt']; q=receipt['quote']
        source=f"از {q['source_label']} " if q['source_label'] else ''
        label={'TRANSFER':'انتقال وجه','PAY_INSTALLMENT':'پرداخت قسط','REGISTER_DESTINATION':'ثبت مقصد مصنوعی'}[row['plan']['kind']]
        due=f"، سررسید {jalali_display(q['installment_due_date'])}" if q['installment_due_date'] else ''
        progress=' این مرحله انجام شد ولی آماده‌سازی مرحله بعد متوقف شد.' if row.get('error_code')=='SEQUENCE_STOPPED' else ''
        return (f"رسید {label}: {source}به {q['target_label']}{due}؛ "
                f"مبلغ {q['amount_rial']:,} ریال، کارمزد {q['fee_rial']:,} ریال. "
                f"تاریخ {jalali_display(receipt['executed_date'])}.{progress}")
    labels={'FAILED':'ناموفق','CANCELLED':'لغو شده','EXPIRED':'منقضی شده','INVALIDATED':'نامعتبر شده'}
    return f"عملیات {labels[row['status']]} است. هیچ اثر مالی از این عملیات ثبت نشده است." + (
        ' مراحل بعدی اجرا نمی‌شوند و رسیدهای قبلی معتبرند.' if row.get('sequence_tail') else '')
