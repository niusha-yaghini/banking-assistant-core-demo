"""Bounded pure arithmetic over backend-owned semantic rows and typed scalars."""
from collections import defaultdict
from fractions import Fraction
from app.v3.domain.banking.access import authorize
from app.v3.domain.queries.catalog import CATALOG, field_spec
from app.v3.application.ports.llm import ProviderError
from .contracts import AnalysisArguments, ResolvedArithmetic, Evidence, MAX_INT, MAX_ROWS, MAX_FRACTION, toman, validate_result, round_even, ratio_text


def checked(n):
    if type(n) is not int or abs(n)>MAX_INT:
        raise ProviderError('COMPUTATION_OVERFLOW')
    return n



def columns(unit):
    return {'IRR':['result_rial','result_toman'],'COUNT':['result_count'],
            'RATIO':['result_ratio'],'COMPARE':['result_comparison']}[unit]


def metric(value,unit):
    if unit=='COMPARE': return {'result_comparison':value},False
    if unit=='RATIO':
        if value is None: return {'result_ratio':None},False
        try: text,rounded=ratio_text(value)
        except ValueError: raise ProviderError('COMPUTATION_OVERFLOW') from None
        return {'result_ratio':text},rounded
    number,rounded=round_even(value); checked(number)
    if unit=='IRR': return {'result_rial':number,'result_toman':toman(number)},rounded
    return {'result_count':number},rounded


def envelope(entity,op,fields,rows,evidence,input_count,*,rounded=False,status=None,allocation=None,ratios=None):
    if len(rows)>MAX_ROWS: raise ProviderError('COMPUTATION_RESULT_BUDGET')
    if status is None:
        status='EMPTY' if not rows else 'UNDEFINED' if any(r.get('result_ratio','defined') is None for r in rows) else 'SUCCESS'
    exact=None
    if ratios is not None:
        exact=[]
        for value in ratios:
            if value is None: exact.append(None); continue
            value=Fraction(value)
            if abs(value.numerator)>MAX_FRACTION or value.denominator>MAX_FRACTION: raise ProviderError('COMPUTATION_OVERFLOW')
            exact.append({'numerator':str(value.numerator),'denominator':str(value.denominator)})
    data={'entity':entity,'operation':op,'status':status,'as_of':min(e.as_of for e in evidence),
          'fields':fields,'items':rows,'count':len(rows),'input_count':input_count,
          'evidence':[e.model_dump(mode='json',by_alias=True,exclude_none=True) for e in evidence],
          'complete':all(e.complete for e in evidence),'rounded':rounded,'allocation':allocation,'exact_ratios':exact}
    return validate_result(data)


def allocation_rows(rows,args,evidence):
    a=args.allocation; remaining=a.target_rial; output=[]; eligible=0
    def capacity_for(row):
        return max(0,min(a.max_per_source_rial,row['available_balance_rial']-a.reserve_per_source_rial-a.fee_per_source_rial))
    # With no explicit priority, largest eligible capacities minimize source
    # count and avoid false shortfalls under the source-count constraint.
    # Stable ties retain the backend's deterministic catalog ordering.
    if not args.query.sort:
        rows=sorted(rows,key=capacity_for,reverse=True)
    for row in rows:
        capacity=capacity_for(row)
        if capacity==0: continue
        eligible+=1
        if not remaining or len(output)>=a.max_sources: continue
        assigned=min(remaining,capacity)
        output.append({'alias':row['alias'],'result_rial':assigned,'result_toman':toman(assigned),
                       'capacity_rial':capacity,'fee_rial':a.fee_per_source_rial})
        remaining-=assigned
    totals={**a.model_dump(),'total_allocated_rial':a.target_rial-remaining,
            'total_fee_rial':checked(sum(r['fee_rial'] for r in output)),
            'shortfall_rial':remaining,'eligible_sources':eligible}
    return envelope('balances','ALLOCATE',['alias','result_rial','result_toman','capacity_rial','fee_rial'],output,evidence,len(rows),
                    status='INSUFFICIENT' if remaining else 'SUCCESS',allocation=totals)


def analyze_rows(rows,args:AnalysisArguments,day,order,coverage):
    """Rows are matched, authorized, joined and sorted before any page limit."""
    if len(rows)>1000: raise ProviderError('COMPUTATION_INPUT_BUDGET')
    q=args.query; op=args.operation
    evidence=[Evidence.model_validate({'entity':q.entity,'as_of':day.isoformat(),
               **{k:v for k,v in coverage.items() if k!='note'}})]
    if op=='ALLOCATE': return allocation_rows(rows,args,evidence)
    def canonical_field(name):
        f=field_spec(q.entity,name,q.include)
        return (name[:-6]+'_rial' if f.unit=='TOMAN' else name), ('IRR' if f.kind=='money' else 'COUNT')
    field,unit=canonical_field(args.field) if args.field else (None,'COUNT')
    second=canonical_field(args.other_field)[0] if args.other_field else None
    if op=='RATIO': unit='RATIO'
    def amount(row,name):
        value=row.get(name)
        if type(value) is not int or value<0 or value>MAX_INT: raise ProviderError('INVALID_COMPUTATION_VALUE')
        if args.sign:
            sign=row.get(args.sign.field)
            if sign not in (args.sign.positive,args.sign.negative): raise ProviderError('INVALID_COMPUTATION_VALUE')
            if sign==args.sign.negative: value=-value
        return value
    def key(row): return tuple(row[f] for f in args.group_by)
    def group_fields(k): return dict(zip(args.group_by,k))
    output=[]; rounded=False; ratios=[] if unit=='RATIO' else None
    if op=='CUMSUM':
        # Preserve the actual ordering, including deterministic stable ties.
        base=list(dict.fromkeys([*args.group_by,*(q.fields or [f for f,_ in order if field_spec(q.entity,f,q.include).displayable]),args.field]))
        if len(rows)>MAX_ROWS: raise ProviderError('COMPUTATION_RESULT_BUDGET')
        running=defaultdict(int)
        for row in rows:
            k=key(row); running[k]=checked(running[k]+amount(row,field))
            values,loss=metric(running[k],unit); rounded|=loss
            output.append({**{f:row[f] for f in base},**values})
    else:
        base=list(args.group_by); groups={}
        if not base and coverage['reason']!='OUTSIDE_ACCESS_WINDOW': groups[()]=[]
        for row in rows: groups.setdefault(key(row),[]).append(row)
        if len(groups)>MAX_ROWS: raise ProviderError('COMPUTATION_RESULT_BUDGET')
        for k,group in groups.items():
            if op=='COUNT': value=len(group)
            elif op=='SUM': value=sum(amount(r,field) for r in group)
            elif not group: continue # Empty MIN/MAX/AVG/RATIO do not invent zero.
            elif op=='RATIO':
                numerator=sum(amount(r,field) for r in group); denominator=sum(amount(r,second) for r in group)
                value=Fraction(numerator,denominator) if denominator else None
            else:
                vals=[amount(r,field) for r in group]
                value=min(vals) if op=='MIN' else max(vals) if op=='MAX' else max(vals)-min(vals) if op=='RANGE' else Fraction(sum(vals),len(vals))
            values,loss=metric(value,unit); rounded|=loss
            output.append({**group_fields(k),**values})
            if ratios is not None: ratios.append(value)
    return envelope(q.entity,op,base+columns(unit),output,evidence,len(rows),rounded=rounded,ratios=ratios)


class ComputationService:
    def __init__(self,semantic): self.semantic=semantic
    async def compute(self,context,args):
        authorize(context)
        args=AnalysisArguments.model_validate(args.model_dump(mode='json',by_alias=True,exclude_none=True))
        _,day,rows,_,order,coverage=await self.semantic.analysis_rows(context,args.query)
        result=analyze_rows(rows,args,day,order,coverage)
        authorize(context)
        return result


def calculate(context,args:ResolvedArithmetic):
    authorize(context)
    left,right=args.left,args.right; op=args.operation
    a,b=Fraction(left.numerator,left.denominator),Fraction(right.numerator,right.denominator)
    lu,ru=left.unit,right.unit
    evidence=[]
    for ev in [*left.evidence,*right.evidence]:
        if ev not in evidence: evidence.append(ev)
    if not evidence or len(evidence)>8: raise ProviderError('COMPUTATION_INPUT_BUDGET')
    # Money is always canonical IRR; never multiply two monetary amounts or
    # compare incompatible dimensions. Ratios and counts are dimensionless only
    # for multiplication/division, not addition/comparison with money.
    if op in ('ADD','SUBTRACT','COMPARE'):
        if lu!=ru: raise ProviderError('INVALID_COMPUTATION_UNIT')
        unit='COMPARE' if op=='COMPARE' else lu
        value=('LT' if a<b else 'GT' if a>b else 'EQ') if op=='COMPARE' else a+b if op=='ADD' else a-b
    elif op=='MULTIPLY':
        if lu==ru=='IRR': raise ProviderError('INVALID_COMPUTATION_UNIT')
        unit='IRR' if 'IRR' in (lu,ru) else 'RATIO' if 'RATIO' in (lu,ru) else 'COUNT'
        value=a*b
    else:
        if lu==ru: unit='RATIO'
        elif lu=='IRR' and ru in ('COUNT','RATIO'): unit='IRR'
        elif lu=='COUNT' and ru=='RATIO': unit='COUNT'
        elif lu=='RATIO' and ru=='COUNT': unit='RATIO'
        else: raise ProviderError('INVALID_COMPUTATION_UNIT')
        if not b:
            # Undefined ratio is typed, not an invented infinity or zero.
            return envelope('derived',op,['result_ratio'],[{'result_ratio':None}],evidence,2,rounded=left.rounded or right.rounded,ratios=[None])
        value=a/b
    row,loss=metric(value,unit)
    return envelope('derived',op,columns(unit),[row],evidence,2,rounded=loss or left.rounded or right.rounded,ratios=[value] if unit=='RATIO' else None)
