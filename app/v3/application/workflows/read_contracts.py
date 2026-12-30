"""Data-only plans and selection checkpoints shared by storage and workflow validation."""
from copy import deepcopy
from typing import Annotated, Literal
from pydantic import Field, model_validator
from app.v3.domain.types import Contract, Identifier, JsonObject, ValueReference, contains_reference
from app.v3.domain.financial.contracts import Alias
from app.v3.domain.queries.contracts import Period, SemanticPeriod, QueryArguments, predicates
from ..computation.contracts import AnalysisArguments
from ..ports.llm import ProviderError


class Month(Contract):
    month: Annotated[int, Field(strict=True, ge=1, le=12)]
    year: Annotated[int, Field(strict=True, ge=1278, le=1478)] | None = None

ALL_ACCOUNTS = 'در کل (همه حساب‌ها)'

Direction = Literal['DEBIT','CREDIT','BOTH']


class SpendingArguments(Contract):
    months: Annotated[list[Month], Field(min_length=1,max_length=12)] | None = None
    last_n: Annotated[int, Field(strict=True,ge=1,le=12)] | None = None
    period: Period | SemanticPeriod | None = None
    direction: Direction = 'DEBIT'
    account_alias: Alias | None = None
    all_accounts: bool = False
    account_scope: Literal['EACH_ACCOUNT'] | None = None
    completion: Literal['final'] = 'final'

    @model_validator(mode='after')
    def one_period(self):
        if sum(x is not None for x in (self.months,self.last_n,self.period))>1:
            raise ValueError('Choose one period')
        if sum((self.account_alias is not None,self.all_accounts,self.account_scope is not None))>1:
            raise ValueError('Conflicting account scope')
        return self

class Step(Contract):
    id: Identifier
    tool: Literal['query_and_present','aggregate_and_present','calculate_and_present','account_overview']
    arguments: JsonObject

class ReadPlan(Contract):
    steps: Annotated[list[Step],Field(min_length=1,max_length=5)]
    outputs: Annotated[list[Identifier],Field(min_length=1,max_length=5)]

    @model_validator(mode='after')
    def graph(self):
        seen=set()
        for step in self.steps:
            if step.id in seen: raise ValueError('Duplicate plan step')
            # Earlier step references only; no arbitrary historical observations.
            references(step.arguments,seen)
            seen.add(step.id)
        if len(set(self.outputs))!=len(self.outputs) or not set(self.outputs)<=seen:
            raise ValueError('Invalid plan outputs')
        return self

def references(value,allowed,mapping=None):
    if isinstance(value,dict):
        if 'observation_id' in value: raise ValueError('Direct observation references are not accepted in plans')
        if 'step_ref' in value:
            if set(value)!={'step_ref','path'}: raise ValueError('Invalid plan reference')
            ref=ValueReference.model_validate({'observation_id':value['step_ref'],'path':value['path']})
            if ref.observation_id not in allowed or not ref.path:
                raise ValueError('Invalid plan dependency')
            return {'observation_id':mapping[ref.observation_id] if mapping is not None else ref.observation_id,'path':list(ref.path)}
        return {k:references(v,allowed,mapping) for k,v in value.items()}
    if isinstance(value,list): return [references(v,allowed,mapping) for v in value]
    return value


SCOPE_FIELDS={'account_id','account.account_id','account.alias'}


def query_of(name,args):
    if name in ('query_and_present','query_banking'): return args if args.get('entity')=='transactions' else None
    if name in ('aggregate_and_present','count_and_present','compute_banking'):
        q=args.get('query',args)
        return q if isinstance(q,dict) and q.get('entity')=='transactions' else None
    if name=='list_transactions': return args
    return None


def strip_simple_scope(node):
    """Remove a standalone account equality when user chooses the account.

    Never rewrite OR, negation, or mixed relational expressions silently.
    """
    if node is None: return None
    if node.get('op')=='AND':
        children=[c for p in node['children'] if (c:=strip_simple_scope(p)) is not None]
        return None if not children else children[0] if len(children)==1 else {'op':'AND','children':children}
    if node.get('op')=='OR':
        from app.v3.domain.queries.contracts import Group
        if any(p.field in SCOPE_FIELDS for p in predicates(Group.model_validate(node))):
            raise ProviderError('INVALID_TOOL_CALL')
        return node
    if node.get('field') in SCOPE_FIELDS:
        if node.get('op')!='EQ': raise ProviderError('INVALID_TOOL_CALL')
        return None
    return node


class PendingTransaction(Contract):
    kind: Literal['transaction_scope']='transaction_scope'
    tool: Literal['query_and_present','aggregate_and_present','count_and_present','execute_read_plan']
    arguments: JsonObject

    @model_validator(mode='after')
    def shape(self):
        if self.tool=='execute_read_plan':
            plan=ReadPlan.model_validate(self.arguments)
            scoped=[query_of(s.tool,s.arguments) for s in plan.steps]
            if not any(scoped):
                raise ValueError('Missing transaction query')
            for query in scoped:
                if query is not None:
                    if query.get('cursor') or strip_simple_scope(query.get('filter'))!=query.get('filter'):
                        raise ValueError('Preselected account in pending plan')
            return self
        raw=deepcopy(self.arguments)
        presentation=raw.pop('presentation','auto'); completion=raw.pop('completion','final')
        if presentation not in ('auto','table','list','bar','line','metric') or completion!='final': raise ValueError('Invalid terminal display')
        model=QueryArguments if self.tool=='query_and_present' else AnalysisArguments
        validated=model.model_validate(raw)
        q=validated if self.tool=='query_and_present' else validated.query
        if q.entity!='transactions' or q.cursor or any(p.field in SCOPE_FIELDS for p in predicates(q.filter)):
            raise ValueError('Invalid pending transaction scope')
        if contains_reference(raw): raise ValueError('Unresolved transaction reference')
        return self
