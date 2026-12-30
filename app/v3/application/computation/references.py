"""Resolve scalar operands from scoped, typed same-run observations or exact user spans.

The native model only proposes references, not trusted resolved values or units.
"""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import re
from pydantic import ValidationError
from ..agent.executor import resolve
from app.v3.domain.banking.contracts import validate_result as validate_legacy
from app.v3.domain.banking.access import PERMISSION
from ..contracts import ValueReference
from app.v3.domain.queries.catalog import CATALOG, QUERY_SOURCE, field_spec
from app.v3.domain.queries.contracts import validate_query_result
from app.v3.application.ports.llm import ProviderError
from ..responses.operands import monetary_operand, _normalize, _words_amount, _WORDS, _SCALES
from app.v3.domain.security.context import AccessDenied
from .contracts import SOURCE, MAX_INT, Evidence, Scalar, UserOperand, ExactRatio, validate_result


def evidence_for(data):
    partial=False
    if data['source']==QUERY_SOURCE:
        c=data['coverage']; partial=bool(data['page']['offset'] or data['page']['has_more'])
        value={k:v for k,v in c.items() if k not in ('note','calendar','timezone')}
    elif data['entity']=='transactions':
        c=data['coverage']; period={'from':c['from'],'to':c['to']}
        value={'complete':False,'reason':'LIMITED_SYNTHETIC_SAMPLE','requested':period,'accessible':period,'effective':period}
    else:
        value={'complete':True,'reason':'SNAPSHOT'}
    return [Evidence.model_validate({**value,'entity':data['entity'],'as_of':data['as_of'],
              'complete':value['complete'] and not partial,'page_partial':partial})]


def scalar_ref(ref,observations,context,run,parents):
    # Generic resolver applies expiry, scope and path checks; additional typed
    # source/field checks below prevent using arbitrary metadata or secrets.
    ref=ValueReference.model_validate(ref)
    resolve(ref.model_dump(mode='json'),observations,context,run.run_id,parents)
    try:
        obs=observations[ref.observation_id]
        context.require_access(obs.scope,permissions=PERMISSION)
        if obs.scope!=run.scope or obs.run_id!=run.run_id or obs.created_at<run.created_at or obs.created_at>datetime.now(timezone.utc):
            raise ValueError()
        p=tuple(ref.path); raw=obs.data
        if raw.get('source')!=obs.source: raise ValueError()
        rounded=False
        if obs.source==SOURCE:
            data=validate_result(raw); evidence=[Evidence.model_validate(e) for e in data['evidence']]; rounded=data['rounded']
            if len(p)==1 and p[0] in ('count','input_count'):
                value=data[p[0]]; unit='COUNT'
            elif len(p)==3 and p[0]=='items' and type(p[1]) is int and 0<=p[1]<len(data['items']):
                row=data['items'][p[1]]; key=p[2]
                if key in ('result_rial','result_toman') and key in row:
                    value=row['result_rial']; unit='IRR'
                elif key=='result_count' and key in row:
                    value=row[key]; unit='COUNT'
                elif key=='result_ratio' and key in row and row[key] is not None:
                    value=ExactRatio.model_validate(data['exact_ratios'][p[1]]).fraction(); unit='RATIO'
                    # Exact fraction, not the rounded presentation, is composed.
                    rounded=False
                elif key in ('capacity_rial','fee_rial') and data['operation']=='ALLOCATE' and key in row:
                    value=row[key]; unit='IRR'
                else:
                    value,unit=row_value(data,row,key)
            elif len(p)==2 and p[0]=='allocation' and p[1] in ('target_rial','total_allocated_rial','total_fee_rial','shortfall_rial'):
                value=data['allocation'][p[1]]; unit='IRR'
            else: raise ValueError()
        elif obs.source in ('mock-banking-v1','omidbank-simulator-v1',QUERY_SOURCE):
            data=validate_query_result(raw) if obs.source==QUERY_SOURCE else validate_legacy(raw['entity'],raw)
            evidence=evidence_for(data)
            if len(p)==1 and p[0]=='count': value=data['count']; unit='COUNT'
            elif p==('page','total_matches') and obs.source==QUERY_SOURCE: value=data['page']['total_matches']; unit='COUNT'
            elif len(p)==2 and p[0]=='summary' and data['entity']=='accounts' and p[1] in ('total_balance_rial','total_balance_toman'):
                value=data['summary']['total_balance_rial']; unit='IRR'
            elif len(p)==3 and p[0]=='items' and type(p[1]) is int and 0<=p[1]<len(data['items']):
                value,unit=row_value(data,data['items'][p[1]],p[2])
            else: raise ValueError()
        else: raise ValueError()
        value=Fraction(value)
        return Scalar(numerator=value.numerator,denominator=value.denominator,unit=unit,evidence=evidence,rounded=rounded)
    except (ValueError,KeyError,TypeError,IndexError,ValidationError,AccessDenied,OverflowError,InvalidOperation):
        raise ProviderError('INVALID_REFERENCE') from None


def row_value(data,row,key):
    if key not in row or data['entity'] not in CATALOG: raise ValueError()
    spec=field_spec(data['entity'],key,CATALOG[data['entity']].relations)
    if not spec.displayable or spec.kind not in ('money','integer'): raise ValueError()
    if spec.kind=='money':
        # Never back-convert a rounded/projected toman value into authoritative
        # rial. Require the authoritative companion field in the observation.
        canonical=key[:-6]+'_rial' if spec.unit=='TOMAN' else key
        value=row[canonical]; unit='IRR'
    else: value=row[key]; unit='COUNT'
    if type(value) is not int or not 0<=value<=MAX_INT: raise ValueError()
    return value,unit


def exact_user_operand(operand,request):
    """Only an exact, bounded span of the current request may supply a literal."""
    operand=UserOperand.model_validate(operand)
    try:
        phrase=_normalize(operand.phrase); req=_normalize(request)
        if operand.unit in ('IRR','TOMAN'):
            value=monetary_operand(phrase,req,'amount_rial' if operand.unit=='IRR' else 'amount_toman')
            if operand.unit=='TOMAN': value*=10
            return Scalar(numerator=value,unit='IRR')
        match=re.search(r'(?<!\w)'+re.escape(phrase)+r'(?!\w)',req)
        if not phrase or not match: raise ValueError()
        before=req[:match.start()].rstrip().split(); after=req[match.end():].lstrip().split()
        def number_word(token):
            t=token.strip('،,؛;:.!?؟()'); return t in _WORDS or t in _SCALES or t.isdecimal()
        if before and (number_word(before[-1]) or (before[-1]=='و' and len(before)>1 and number_word(before[-2]))): raise ValueError()
        if after and (number_word(after[0]) or (after[0]=='و' and len(after)>1 and number_word(after[1]))): raise ValueError()
        if operand.unit=='PERCENT':
            m=re.fullmatch(r'(.+?)(?:\s*[%٪]|\s+درصد)',phrase)
            if not m: raise ValueError()
            expression=m[1].strip()
            if re.fullmatch(r'[0-9]{1,9}(?:[.٫][0-9]{1,6})?',expression):
                number=Fraction(Decimal(expression.replace('٫','.')))
            else: number=Fraction(_words_amount(expression))
            value=number/100; unit='RATIO'
        else:
            if after and after[0].strip('،,؛;:.!?؟()') in ('تومان','تومن','ریال','درصد','%','٪'): raise ValueError()
            value=Fraction(int(phrase) if re.fullmatch(r'[0-9]{1,18}',phrase) else _words_amount(phrase)); unit='COUNT'
        if value<0: raise ValueError()
        return Scalar(numerator=value.numerator,denominator=value.denominator,unit=unit)
    except (ValueError,KeyError,ValidationError,InvalidOperation,OverflowError,ProviderError):
        raise ProviderError('INVALID_TOOL_CALL') from None


def resolve_arithmetic(proposed,observations,context,run,parents):
    left=scalar_ref(proposed['left'],observations,context,run,parents)
    right_raw=proposed['right']
    right=(scalar_ref(right_raw,observations,context,run,parents) if 'observation_id' in right_raw
           else exact_user_operand(right_raw,run.original_request))
    return {'operation':proposed['operation'],'left':left.model_dump(mode='json',by_alias=True),
            'right':right.model_dump(mode='json',by_alias=True)}


def resolve_analysis(proposed,observations,context,run,parents):
    # The direct HTTP lab receives an explicit numeric hypothetical plan. The
    # natural-language agent must additionally ground the requested target in
    # the current user's own amount phrase, not in generated arithmetic.
    if proposed.get('operation')=='ALLOCATE':
        phrase=proposed.get('allocation_target_phrase')
        if not phrase: raise ProviderError('INVALID_TOOL_CALL')
        target=proposed['allocation']['target_rial']
        values=[]
        for unit in ('IRR','TOMAN'):
            try: values.append(exact_user_operand({'phrase':phrase,'unit':unit},run.original_request).numerator)
            except ProviderError: pass
        if target not in values: raise ProviderError('INVALID_TOOL_CALL')
    return resolve(proposed,observations,context,run.run_id,parents)
