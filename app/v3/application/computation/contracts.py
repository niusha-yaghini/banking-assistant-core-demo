"""M06: finite typed analytical plans and deterministic result envelopes.

No expressions, SQL, arbitrary data supplied by the model, or bank writes.
Money is calculated in integer IRR; TOMAN is an exact display conversion.
"""
from typing import Annotated, Literal
from fractions import Fraction
from datetime import date
from pydantic import Field, model_validator
from app.v3.domain.types import Contract, JsonObject, ValueReference, NonNegativeInt
from app.v3.domain.queries.catalog import CATALOG, EntityName, field_spec, valid_value
from app.v3.domain.queries.contracts import QueryArguments, FieldName, ISODate, Period

SOURCE = 'mock-banking-compute-v1'
MAX_INT = 9_223_372_036_854_775_807
MAX_ROWS = 100
MAX_FRACTION = 10**64-1
Integer = Annotated[int, Field(strict=True, ge=-MAX_INT, le=MAX_INT)]
Nonnegative = Annotated[int, Field(strict=True, ge=0, le=MAX_INT)]
Op = Literal['COUNT','SUM','MIN','MAX','AVG','RANGE','CUMSUM','RATIO','ALLOCATE']
ArithmeticOp = Literal['ADD','SUBTRACT','MULTIPLY','DIVIDE','COMPARE']

class SignRule(Contract):
    field: FieldName
    positive: Annotated[str, Field(strict=True, min_length=1, max_length=64)]
    negative: Annotated[str, Field(strict=True, min_length=1, max_length=64)]

class Allocation(Contract):
    target_rial: Annotated[int, Field(strict=True, gt=0, le=MAX_INT)]
    fee_per_source_rial: Nonnegative
    reserve_per_source_rial: Nonnegative
    max_per_source_rial: Annotated[int, Field(strict=True, gt=0, le=MAX_INT)]
    max_sources: Annotated[int, Field(strict=True, ge=1, le=20)]

class AnalysisArguments(Contract):
    query: QueryArguments
    operation: Op
    field: FieldName | None = None
    other_field: FieldName | None = None
    group_by: Annotated[list[FieldName], Field(max_length=2)] = Field(default_factory=list)
    sign: SignRule | None = None
    allocation: Allocation | None = None
    allocation_target_phrase: Annotated[str, Field(strict=True,min_length=1,max_length=128)] | None = None

    @model_validator(mode='after')
    def plan(self):
        q=self.query; op=self.operation
        if q.limit is not None or q.cursor is not None:
            raise ValueError('Analysis cannot aggregate a page; omit limit/cursor')
        if len(set(self.group_by))!=len(self.group_by):
            raise ValueError('Duplicate group field')
        def spec(name):
            try: return field_spec(q.entity,name,q.include)
            except KeyError: raise ValueError('Unknown analysis field') from None
        for name in self.group_by:
            if not spec(name).displayable: raise ValueError('Internal group field')
        if self.allocation_target_phrase is not None and op!='ALLOCATE': raise ValueError('Unexpected allocation target phrase')
        if (self.allocation is not None)!=(op=='ALLOCATE'):
            raise ValueError('Allocation parameters required only for allocation')
        if op=='ALLOCATE':
            if q.entity!='balances' or self.group_by or self.field or self.other_field or self.sign or q.fields:
                raise ValueError('Allocation requires eligible balances query, no projection/group/metric')
        elif op=='COUNT':
            if self.field or self.other_field or self.sign: raise ValueError('COUNT counts matching rows')
        else:
            if not self.field: raise ValueError('Numeric field required')
            f=spec(self.field)
            # Related money can duplicate authoritative assets across a one-to-many
            # join. Relations are for filtering/grouping; aggregate the base entity.
            if '.' in self.field or f.kind not in ('money','integer'):
                raise ValueError('Metric must be a numeric base-entity field')
            if (self.other_field is not None)!=(op=='RATIO'):
                raise ValueError('RATIO requires other_field')
            if self.other_field:
                other=spec(self.other_field)
                if '.' in self.other_field or f.kind!=other.kind:
                    raise ValueError('Ratio requires compatible numeric base fields')
            if self.sign:
                sf=spec(self.sign.field)
                if op not in ('SUM','CUMSUM','AVG') or sf.kind!='enum' or self.sign.positive==self.sign.negative or set((self.sign.positive,self.sign.negative))!=set(sf.values):
                    raise ValueError('Sign rule must cover exactly a two-valued enum')
            if op=='CUMSUM' and not q.sort and not CATALOG[q.entity].default_sort:
                raise ValueError('CUMSUM requires explicit or catalog ordering')
        if op=='CUMSUM':
            if q.fields and any(not spec(f).displayable for f in q.fields): raise ValueError('Cumulative projection must be displayable')
            base=set(self.group_by)|set(q.fields or [s.field for s in q.sort] or [f for f,_ in CATALOG[q.entity].default_sort])|{self.field}
            if len(base)>14: raise ValueError('Computation projection budget exceeded')
        return self

class UserOperand(Contract):
    phrase: Annotated[str, Field(strict=True,min_length=1,max_length=128)]
    unit: Literal['IRR','TOMAN','COUNT','PERCENT']

class ArithmeticArguments(Contract):
    operation: ArithmeticOp
    left: ValueReference
    right: ValueReference | UserOperand

class Evidence(Contract):
    entity: EntityName
    as_of: ISODate
    complete: Annotated[bool,Field(strict=True)]
    reason: Literal['SNAPSHOT','LIMITED_SYNTHETIC_SAMPLE','PARTIAL_ACCESS_WINDOW','OUTSIDE_ACCESS_WINDOW','UNKNOWN_DATES']
    requested: Period | None = None
    accessible: Period | None = None
    effective: Period | None = None
    undated_count: NonNegativeInt | None = None
    page_partial: Annotated[bool,Field(strict=True)] = False

    @model_validator(mode='after')
    def consistency(self):
        date.fromisoformat(self.as_of)
        if self.complete!=(self.reason=='SNAPSHOT' and not self.page_partial):
            raise ValueError('Invalid computation coverage')
        if self.entity=='transactions':
            if self.reason=='SNAPSHOT' or self.requested is None or self.accessible is None or (self.effective is None)!=(self.reason=='OUTSIDE_ACCESS_WINDOW'):
                raise ValueError('Invalid transaction evidence')
            if self.effective and not (self.requested.from_date<=self.effective.from_date<=self.effective.to<=self.requested.to and self.accessible.from_date<=self.effective.from_date<=self.effective.to<=self.accessible.to):
                raise ValueError('Invalid evidence period')
        elif self.entity in ('installments','payment_records') and self.requested is not None:
            if self.accessible is not None or self.effective!=self.requested or self.reason not in ('SNAPSHOT','UNKNOWN_DATES') or (self.reason=='UNKNOWN_DATES')!=bool(self.undated_count):
                raise ValueError('Invalid temporal evidence')
        elif self.reason!='SNAPSHOT' or any((self.requested,self.accessible,self.effective)):
            raise ValueError('Invalid snapshot evidence')
        return self

class Scalar(Contract):
    # Fractions retained internally, never model-proposed as trusted bank data.
    numerator: Annotated[int,Field(strict=True,ge=-MAX_FRACTION,le=MAX_FRACTION)]
    denominator: Annotated[int,Field(strict=True,gt=0,le=MAX_FRACTION)] = 1
    unit: Literal['IRR','COUNT','RATIO']
    evidence: Annotated[list[Evidence],Field(max_length=8)] = Field(default_factory=list)
    rounded: Annotated[bool,Field(strict=True)] = False

    @model_validator(mode='after')
    def dimensions(self):
        if self.unit!='RATIO' and (self.denominator!=1 or abs(self.numerator)>MAX_INT): raise ValueError('Invalid integer scalar')
        return self

class ResolvedArithmetic(Contract):
    operation: ArithmeticOp
    left: Scalar
    right: Scalar

    @model_validator(mode='after')
    def dimensions(self):
        a,b=self.left.unit,self.right.unit
        if (self.operation in ('ADD','SUBTRACT','COMPARE') and a!=b
                or self.operation=='MULTIPLY' and a==b=='IRR'
                or self.operation=='DIVIDE' and b=='IRR' and a!='IRR'):
            raise ValueError('Invalid computation unit')
        if not self.left.evidence: raise ValueError('Missing observation evidence')
        return self

class AllocationSummary(Allocation):
    total_allocated_rial: Nonnegative
    total_fee_rial: Nonnegative
    shortfall_rial: Nonnegative
    eligible_sources: Annotated[int,Field(strict=True,ge=0,le=1000)]

METRIC_FIELDS = frozenset({'result_rial','result_toman','result_count','result_ratio','result_comparison',
                           'capacity_rial','fee_rial'})


def toman(rial):
    # Integer division only, including signed amounts. Fractional toman is
    # exact to a tenth, not rounded or truncated.
    sign='-' if rial<0 else ''
    whole,rem=divmod(abs(rial),10)
    return int(rial//10) if not rem else f'{sign}{whole}.{rem}'

def round_even(value, scale=1):
    value=Fraction(value)*scale
    n,d=abs(value.numerator),value.denominator
    q,r=divmod(n,d)
    if 2*r>d or (2*r==d and q%2): q+=1
    return (-q if value<0 else q),bool(r)


def ratio_text(value):
    scaled,rounded=round_even(value,10**6)
    if abs(scaled)>MAX_INT*10**6: raise ValueError('Ratio overflow')
    sign='-' if scaled<0 else ''; whole,frac=divmod(abs(scaled),10**6)
    return sign+str(whole)+(('.'+f'{frac:06d}'.rstrip('0')) if frac else ''),rounded


class ExactRatio(Contract):
    # String integers avoid loss of precision in JSON/JavaScript inspectors.
    numerator: Annotated[str,Field(strict=True,pattern=r'^-?(?:0|[1-9][0-9]{0,63})$')]
    denominator: Annotated[str,Field(strict=True,pattern=r'^[1-9][0-9]{0,63}$')]

    def fraction(self): return Fraction(int(self.numerator),int(self.denominator))


class ComputationResult(Contract):
    source: Literal['mock-banking-compute-v1'] = SOURCE
    status: Literal['SUCCESS','EMPTY','UNDEFINED','INSUFFICIENT']
    entity: EntityName | Literal['derived']
    operation: Op | ArithmeticOp
    as_of: ISODate
    fields: Annotated[list[FieldName],Field(min_length=1,max_length=16)]
    items: Annotated[list[JsonObject],Field(max_length=MAX_ROWS)]
    count: Annotated[int,Field(strict=True,ge=0,le=MAX_ROWS)]
    input_count: Annotated[int,Field(strict=True,ge=0,le=1000)]
    evidence: Annotated[list[Evidence],Field(min_length=1,max_length=8)]
    complete: Annotated[bool,Field(strict=True)]
    rounded: Annotated[bool,Field(strict=True)] = False
    allocation: AllocationSummary | None = None
    exact_ratios: Annotated[list[ExactRatio | None],Field(max_length=MAX_ROWS)] | None = None

    @model_validator(mode='after')
    def consistency(self):
        from datetime import date
        import re
        date.fromisoformat(self.as_of)
        if self.as_of!=min(e.as_of for e in self.evidence) or self.complete!=all(e.complete for e in self.evidence):
            raise ValueError('Invalid evidence summary')
        if self.count!=len(self.items) or len(set(self.fields))!=len(self.fields):
            raise ValueError('Invalid computed result shape')
        if (self.operation=='ALLOCATE')!=(self.allocation is not None): raise ValueError('Invalid allocation metadata')
        arithmetic=self.operation in ('ADD','SUBTRACT','MULTIPLY','DIVIDE','COMPARE')
        if (self.entity=='derived')!=arithmetic or (not arithmetic and any(e.entity!=self.entity for e in self.evidence)):
            raise ValueError('Invalid computation origin')
        if (self.status=='EMPTY')!= (not self.items and self.operation!='ALLOCATE') or self.status=='INSUFFICIENT' and self.operation!='ALLOCATE':
            raise ValueError('Invalid computation status')
        base=set(self.fields)-METRIC_FIELDS
        try:
            specs={f:field_spec(self.entity,f,CATALOG[self.entity].relations) for f in base}
        except KeyError: raise ValueError('Unknown computation column') from None
        if any(not f.displayable for f in specs.values()): raise ValueError('Internal computation column')
        metric=set(self.fields)&METRIC_FIELDS
        if self.operation=='ALLOCATE': expected={'result_rial','result_toman','capacity_rial','fee_rial'}
        elif 'result_rial' in metric: expected={'result_rial','result_toman'}
        else: expected=metric
        if metric!=expected or (self.operation!='ALLOCATE' and metric not in ({'result_rial','result_toman'},{'result_count'},{'result_ratio'},{'result_comparison'})):
            raise ValueError('Invalid computation metrics')
        required={'COUNT':{'result_count'},'RATIO':{'result_ratio'},'COMPARE':{'result_comparison'}}.get(self.operation)
        if required is not None and metric!=required: raise ValueError('Invalid operation result fields')
        if ('result_ratio' in metric)!=(self.exact_ratios is not None): raise ValueError('Missing exact ratio metadata')
        if self.exact_ratios is not None and len(self.exact_ratios)!=self.count: raise ValueError('Invalid exact ratio count')
        for i,row in enumerate(self.items):
            if set(row)!=set(self.fields): raise ValueError('Invalid computation row')
            for k,v in row.items():
                if k in specs and not valid_value(specs[k],v): raise ValueError('Invalid computed group/source value')
                if k in ('result_rial','result_count','capacity_rial','fee_rial') and (type(v) is not int or abs(v)>MAX_INT or (k in ('capacity_rial','fee_rial') and v<0)):
                    raise ValueError('Invalid exact number')
                if k=='result_toman' and (type(v)!=type(toman(row['result_rial'])) or v!=toman(row['result_rial'])): raise ValueError('Invalid unit conversion')
                if k=='result_ratio' and v is not None and (type(v) is not str or not re.fullmatch(r'-?(?:0|[1-9]\d{0,18})(?:\.\d{1,6})?',v,re.ASCII)):
                    raise ValueError('Invalid ratio')
                if k=='result_ratio':
                    exact=self.exact_ratios[i]
                    if (exact is None)!=(v is None) or exact is not None and ratio_text(exact.fraction())[0]!=v:
                        raise ValueError('Invalid exact ratio')
                if k=='result_comparison' and v not in ('LT','EQ','GT'): raise ValueError('Invalid comparison')
        undefined=any(r.get('result_ratio','defined') is None for r in self.items)
        if (self.status=='UNDEFINED')!=undefined: raise ValueError('Invalid undefined result status')
        if self.allocation:
            a=self.allocation
            if (a.total_allocated_rial!=sum(r['result_rial'] for r in self.items) or a.total_fee_rial!=sum(r['fee_rial'] for r in self.items)
                    or a.total_allocated_rial+a.shortfall_rial!=a.target_rial or self.count>min(a.max_sources,a.eligible_sources)
                    or any(not 0<r['result_rial']<=min(r['capacity_rial'],a.max_per_source_rial) or r['fee_rial']!=a.fee_per_source_rial for r in self.items)
                    or (self.status=='INSUFFICIENT')!=(a.shortfall_rial>0)):
                raise ValueError('Invalid allocation totals')
        return self


def validate_result(data):
    # Preserve explicit null for undefined ratio cells; omit optional metadata.
    result=ComputationResult.model_validate(data)
    output=result.model_dump(mode='json',by_alias=True,exclude_none=True)
    output['items']=result.items
    if result.exact_ratios is not None: output['exact_ratios']=[r.model_dump() if r is not None else None for r in result.exact_ratios]
    return output
