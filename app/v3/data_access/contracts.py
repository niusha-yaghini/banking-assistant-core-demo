"""Typed, bounded semantic query DSL and result envelopes."""
from typing import Annotated, Literal
from pydantic import Field, model_validator
from ..contracts import Contract, ValueReference, JsonObject, Identifier, NonNegativeInt
from .catalog import CATALOG, EntityName, field_spec, valid_value, PERIOD_FIELDS, installment_status_field, INSTALLMENT_STATUS_GROUPS

FieldName = Annotated[str, Field(strict=True, min_length=1, max_length=64, pattern=r'^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)?$')]
Scalar = Annotated[int, Field(strict=True, ge=0, le=9_223_372_036_854_775_807)] | Annotated[str, Field(strict=True, min_length=1, max_length=160)] | Annotated[bool, Field(strict=True)]
Operand = Scalar | ValueReference
ISODate = Annotated[str, Field(strict=True, pattern=r'^\d{4}-\d{2}-\d{2}$')]
Cursor = Annotated[str, Field(strict=True, min_length=24, max_length=96, pattern=r'^[0-9]+\.[A-Za-z0-9_-]+$')]


class Period(Contract):
    from_date: ISODate = Field(alias='from')
    to: ISODate

    @model_validator(mode='after')
    def dates(self):
        from datetime import date
        if date.fromisoformat(self.from_date)>date.fromisoformat(self.to):
            raise ValueError('Invalid period')
        return self


class SemanticPeriod(Contract):
    kind: Literal['TODAY','YESTERDAY','LAST_N','JALALI_MONTH','PREVIOUS_MONTH','CURRENT_MONTH','NEXT_MONTH','CURRENT_WEEK','PREVIOUS_WEEK','YEAR_TO_DATE']
    amount: Annotated[int,Field(strict=True,ge=1,le=365)] | None = None
    unit: Literal['DAY','WEEK','MONTH'] | None = None
    month: Annotated[int,Field(strict=True,ge=1,le=12)] | None = None
    year: Annotated[int,Field(strict=True,ge=1279,le=1477)] | None = None

    @model_validator(mode='after')
    def shape(self):
        supplied={k for k in ('amount','unit','month','year') if getattr(self,k) is not None}
        if self.kind=='LAST_N':
            if supplied != {'amount','unit'} or self.amount > {'DAY':365,'WEEK':52,'MONTH':36}[self.unit]:
                raise ValueError('Invalid relative period')
        elif self.kind=='JALALI_MONTH':
            if 'month' not in supplied or supplied-{'month','year'}: raise ValueError('Invalid month')
        elif supplied: raise ValueError('Unexpected period fields')
        return self


class Predicate(Contract):
    field: FieldName
    op: Literal['EQ','NE','GT','GTE','LT','LTE','IN','BETWEEN','IS_NULL','IN_PERIOD']
    value: Operand | Annotated[list[Operand], Field(min_length=1,max_length=20)] | None = None

    @model_validator(mode='after')
    def shape(self):
        if self.op=='IS_NULL':
            if self.value is not None: raise ValueError('IS_NULL takes no operand')
        elif self.op in ('IN','BETWEEN','IN_PERIOD'):
            if not isinstance(self.value,list) or (self.op!='IN' and len(self.value)!=2):
                raise ValueError('Invalid list operand')
        elif self.value is None or isinstance(self.value,list):
            raise ValueError('Invalid scalar operand')
        return self


class Group(Contract):
    op: Literal['AND','OR']
    children: Annotated[list['Predicate | Group'], Field(min_length=1,max_length=8)]


Group.model_rebuild()


class SortKey(Contract):
    field: FieldName
    direction: Literal['ASC','DESC'] = 'ASC'


def predicates(node, depth=1):
    if depth>4:
        raise ValueError('Filter depth exceeded')
    if node is None:
        return []
    if isinstance(node, Predicate):
        return [node]
    result=[]
    for child in node.children:
        result.extend(predicates(child,depth+1))
        if len(result)>20:
            raise ValueError('Filter complexity exceeded')
    return result


class QueryArguments(Contract):
    entity: EntityName
    fields: Annotated[list[FieldName],Field(min_length=1,max_length=12)] | None = None
    include: Annotated[list[FieldName],Field(max_length=2)] = Field(default_factory=list)
    filter: Predicate | Group | None = None
    sort: Annotated[list[SortKey],Field(max_length=3)] = Field(default_factory=list)
    period: Period | SemanticPeriod | None = None
    limit: Annotated[int,Field(strict=True,ge=1,le=100)] | None = None
    cursor: Cursor | ValueReference | None = None

    @model_validator(mode='after')
    def semantic_contract(self):
        spec=CATALOG[self.entity]
        if len(set(self.include))!=len(self.include) or not set(self.include)<=set(spec.relations):
            raise ValueError('Invalid include')
        if self.period is not None and self.entity not in PERIOD_FIELDS:
            raise ValueError('Period is not supported for entity')
        def field(name):
            try:
                return field_spec(self.entity,name,self.include)
            except KeyError:
                raise ValueError('Unknown query field') from None
        if self.fields is not None:
            if len(set(self.fields))!=len(self.fields): raise ValueError('Duplicate fields')
            for name in self.fields: field(name)
        if len({s.field for s in self.sort})!=len(self.sort): raise ValueError('Duplicate sort field')
        for order in self.sort:
            if not field(order.field).sortable: raise ValueError('Invalid sort field')
        for pred in predicates(self.filter):
            f=field(pred.field)
            if pred.op not in f.operators: raise ValueError('Invalid operator')
            values=pred.value if isinstance(pred.value,list) else [pred.value]
            for value in values:
                if pred.op=='IS_NULL' or isinstance(value,ValueReference): continue
                if (pred.op in ('EQ','NE','IN') and isinstance(value,str) and value in INSTALLMENT_STATUS_GROUPS
                        and installment_status_field(self.entity,pred.field,self.include)): continue
                if not valid_value(f,value): raise ValueError('Invalid operand type')
            if pred.op in ('BETWEEN','IN_PERIOD') and not any(isinstance(v,ValueReference) for v in values):
                if values[0]>values[1]: raise ValueError('Invalid range')
        return self


class DescribeArguments(Contract):
    entity: EntityName | None = None


class DescribeResult(Contract):
    status: Literal['SUCCESS'] = 'SUCCESS'
    source: Literal['semantic-catalog-v1'] = 'semantic-catalog-v1'
    catalog_version: Literal[1] = 1
    entities: Annotated[list[JsonObject],Field(min_length=1,max_length=12)]


class QueryCoverage(Contract):
    undated_count: NonNegativeInt | None = None
    complete: Annotated[bool,Field(strict=True)]
    note: Annotated[str,Field(max_length=200)]
    reason: Literal['SNAPSHOT','LIMITED_SYNTHETIC_SAMPLE','PARTIAL_ACCESS_WINDOW','OUTSIDE_ACCESS_WINDOW','UNKNOWN_DATES']
    calendar: Literal['GREGORIAN'] = 'GREGORIAN'
    timezone: Literal['UTC'] = 'UTC'
    requested: Period | None = None
    accessible: Period | None = None
    effective: Period | None = None


class Page(Contract):
    limit: Annotated[int,Field(strict=True,ge=1,le=100)]
    offset: Annotated[int,Field(strict=True,ge=0,le=1000)]
    total_matches: Annotated[int,Field(strict=True,ge=0,le=1000)]
    has_more: Annotated[bool,Field(strict=True)]
    next_cursor: Cursor | None = None


class QueryResult(Contract):
    status: Literal['SUCCESS','EMPTY']
    source: Literal['mock-banking-query-v1'] = 'mock-banking-query-v1'
    catalog_version: Literal[1] = 1
    entity: EntityName
    currency: Literal['IRR'] = 'IRR'
    as_of: ISODate
    fields: Annotated[list[FieldName],Field(min_length=1,max_length=12)]
    items: Annotated[list[JsonObject],Field(max_length=100)]
    count: Annotated[int,Field(strict=True,ge=0,le=100)]
    coverage: QueryCoverage
    page: Page
    empty_reason: Literal['OUTSIDE_ACCESS_WINDOW','NO_ROWS_IN_SCOPE','FILTER_NO_MATCH'] | None = None
    row_identity_refs: Annotated[list[Identifier],Field(max_length=100)] | None = None

    @model_validator(mode='after')
    def consistency(self):
        from datetime import date
        date.fromisoformat(self.as_of)
        includes=CATALOG[self.entity].relations
        if len(set(self.fields))!=len(self.fields): raise ValueError('Duplicate result fields')
        try:
            specs={f:field_spec(self.entity,f,includes) for f in self.fields}
        except KeyError:
            raise ValueError('Unknown result field') from None
        for row in self.items:
            if set(row)!=set(specs) or any(not (v is None and f.split('.')[-1]=='due_date') and not valid_value(specs[f],v) for f,v in row.items()):
                raise ValueError('Invalid result row')
        if self.row_identity_refs is not None:
            key=CATALOG[self.entity].key
            if (key is None or len(self.row_identity_refs)!=len(self.items)
                    or len(set(self.row_identity_refs))!=len(self.row_identity_refs)
                    or any(key in row and row[key]!=ref for row,ref in zip(self.items,self.row_identity_refs))):
                raise ValueError('Invalid row identity provenance')
        page=self.page
        if (self.count!=len(self.items) or (self.status=='EMPTY')!=(self.count==0)
                or page.offset>page.total_matches or self.count!=min(page.limit,page.total_matches-page.offset)
                or page.has_more!=(page.offset+self.count<page.total_matches)
                or page.has_more!=(page.next_cursor is not None)):
            raise ValueError('Invalid pagination')
        c=self.coverage
        if self.entity=='transactions':
            if c.complete or c.reason=='SNAPSHOT' or c.requested is None or c.accessible is None:
                raise ValueError('Invalid transaction coverage')
            if (c.effective is None)!=(c.reason=='OUTSIDE_ACCESS_WINDOW'):
                raise ValueError('Invalid effective period')
            if c.effective and not (c.requested.from_date<=c.effective.from_date<=c.effective.to<=c.requested.to
                                    and c.accessible.from_date<=c.effective.from_date<=c.effective.to<=c.accessible.to):
                raise ValueError('Invalid coverage range')
            if c.effective is None and self.count:
                raise ValueError('Rows outside coverage')
            if 'date' in self.fields and c.effective and any(not c.effective.from_date<=r['date']<=c.effective.to for r in self.items):
                raise ValueError('Rows outside coverage')
        elif self.entity in ('installments','payment_records') and c.requested is not None:
            if c.accessible is not None or c.effective!=c.requested or c.complete!=(c.reason=='SNAPSHOT') or c.reason not in ('SNAPSHOT','UNKNOWN_DATES') or (c.reason=='UNKNOWN_DATES')!=bool(c.undated_count):
                raise ValueError('Invalid temporal coverage')
            field=PERIOD_FIELDS[self.entity]
            if field in self.fields and any(r[field] is None or not c.requested.from_date<=r[field]<=c.requested.to for r in self.items):
                raise ValueError('Rows outside coverage')
        elif not c.complete or c.reason!='SNAPSHOT' or any((c.requested,c.accessible,c.effective)):
            raise ValueError('Invalid snapshot coverage')
        return self


def validate_query_result(data):
    return QueryResult.model_validate(data).model_dump(mode='json',by_alias=True,exclude_none=True)
