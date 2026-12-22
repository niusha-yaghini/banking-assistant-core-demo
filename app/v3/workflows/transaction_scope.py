"""Backend-owned account scope for transaction workflows and structured choices.

Scope is grounded only after a typed read is selected. No text-to-tool routing.
Single and compound terminal reads resume from a validated plan without
new inference. Only the server creates pending plans.
"""
import asyncio
import re
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4
from pydantic import Field, model_validator
from ..contracts import Contract, JsonObject, InteractionBlock, InteractionOption, TextBlock
from app.v3.domain.queries.contracts import QueryArguments, predicates
from ..computation.contracts import AnalysisArguments
from app.v3.application.ports.llm import ProviderError
from ..interactions.values import InvalidInteraction
from ..responses.binding import RenderedResponse
from .analytical import ALL_ACCOUNTS, explicit_each
from app.v3.domain.financial.aliases import alias_key
from app.v3.domain.financial.transfer_slots import alias_variants

TERMINAL_TOOLS=('query_and_present','aggregate_and_present','count_and_present')
ALL_PHRASES=('همه حساب ها','همه حساب هام','همه حساب هایم','همه حسابام','همه حسابها','تمام حساب ها','تمام حساب هام','تمام حسابام','کل حساب ها','کل حسابام','کل حساب هام','همه حساب های من','تمام حساب های من','همه حسابهای من','در کل')
SCOPE_FIELDS={'account_id','account.account_id','account.alias'}


def mentions(text,phrase):
    return bool(re.search(r'(?<!\w)'+re.escape(phrase)+r'(?!\w)',text))


def scope_from_text(text,accounts):
    text=alias_key(text)
    if any(mentions(text,p) for p in ('به جز','بجز','غیر از','به غیر از','یا','به جای')): return 'ASK',None
    matches=[a for a in accounts if any(mentions(text,v) for v in alias_variants(a['alias']))]
    all_accounts=any(mentions(text,p) for p in ALL_PHRASES)
    each=explicit_each(text)
    if not matches and each: return 'EACH',None
    if not matches and all_accounts: return 'ALL',None
    if len(matches)==1 and not (all_accounts or each): return 'ONE',matches[0]
    return 'ASK',None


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


def apply_scope(name,args,mode,account=None,*,replace_scope=False):
    raw=deepcopy(args)
    if name=='execute_read_plan':
        for step in raw['steps']:
            step['arguments']=apply_scope(step['tool'],step['arguments'],mode,account,replace_scope=replace_scope)
        return raw
    q=query_of(name,raw)
    if q is None: return raw
    if name=='list_transactions':
        if mode=='ONE': raw['account_id']=account['account_id']
        elif replace_scope: raw.pop('account_id',None)
        return raw
    if replace_scope:
        if q.get('cursor'): raise ProviderError('INVALID_TOOL_CALL')
        f=strip_simple_scope(q.get('filter'))
        if f is None: q.pop('filter',None)
        else: q['filter']=f
    if mode=='ONE':
        p={'op':'EQ','field':'account_id','value':account['account_id']}
        f=q.get('filter')
        # An identical existing restriction does not change paging identity.
        if f!=p:
            if f and f.get('op')=='AND' and p in f['children']: pass
            elif f and f.get('op')=='AND' and len(f['children'])<8: q['filter']={**f,'children':[*f['children'],p]}
            else: q['filter']={'op':'AND','children':[f,p]} if f else p
    if mode=='EACH':
        if name in ('aggregate_and_present','count_and_present','compute_banking'):
            if 'account' not in q.get('include',[]): q['include']=[*q.get('include',[]),'account']
            if 'account.alias' not in raw.get('group_by',[]): raw['group_by']=['account.alias',*raw.get('group_by',[])]
        elif name in ('query_and_present','query_banking'):
            if 'account' not in q.get('include',[]): q['include']=[*q.get('include',[]),'account']
            if q.get('fields') and 'account.alias' not in q['fields']: q['fields']=['account.alias',*q['fields']]
    return raw


class PendingTransaction(Contract):
    kind: Literal['transaction_scope']='transaction_scope'
    tool: Literal['query_and_present','aggregate_and_present','count_and_present','execute_read_plan']
    arguments: JsonObject

    @model_validator(mode='after')
    def shape(self):
        if self.tool=='execute_read_plan':
            from .read_plan import ReadPlan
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
        from ..agent.executor import contains_reference
        if contains_reference(raw): raise ValueError('Unresolved transaction reference')
        return self


def choice_block(accounts, pending=None):
    from ..interactions.service import TTL
    prompt='تراکنش‌های کدام حساب را می‌خواهید بررسی کنم؟'
    block=InteractionBlock(interaction_id=uuid4().hex,kind='action_buttons',prompt=prompt,
        options=tuple(InteractionOption(option_id=uuid4().hex,label=a) for a in (*[a['alias'] for a in accounts],ALL_ACCOUNTS)),
        continuation='collect' if pending else 'agent',expires_at=datetime.now(timezone.utc)+TTL,
        analysis_request=pending.model_dump(mode='json') if pending else None)
    return RenderedResponse('\n'.join([prompt,*(o.label for o in block.options)]),blocks=(block,),terminal_workflow='transaction_scope')


async def account_rows(catalog,context,run,settings):
    cap=catalog.get('list_accounts')
    if cap is None: raise ProviderError('INVALID_TOOL_CALL')
    cap.authorize(context,run.scope)
    value=await asyncio.wait_for(cap.execute(context,cap.arguments()),settings.read_tool_timeout_seconds)
    rows=cap.result_schema.model_validate(value).model_dump(mode='json')['items']
    # Historical transactions remain visible for owned inactive accounts too.
    return rows


def validated_update(executor,call,raw):
    # Raw here is the already resolved, canonical form. Count's public shortcut
    # has been compiled; revalidate via the resolved backend schema, not by
    # applying the model-facing normalizer twice.
    import json
    from pydantic import ValidationError
    from ..agent.executor import contains_reference
    cap=call.capability
    cap.authorize(executor.context,executor.run.scope)
    try:
        args=(cap.resolved_arguments or cap.arguments).model_validate(raw)
        normalized=args.model_dump(mode='json',by_alias=True,exclude_none=True)
        if contains_reference(normalized): raise ValueError('Unresolved reference')
    except (ValidationError,ValueError): raise ProviderError('INVALID_TOOL_CALL') from None
    identity=cap.fingerprint_adapter(deepcopy(normalized)) if cap.fingerprint_adapter else normalized
    fingerprint=(executor.context.customer_id,executor.context.conversation_id,cap.name,cap.version,cap.source,json.dumps(identity,sort_keys=True),tuple(sorted(call.parents)))
    return replace(call,arguments=args,normalized=normalized,fingerprint=fingerprint)


async def before_dispatch(validated,executor,catalog,settings,context,run):
    direct=[c for c in validated if query_of(c.capability.name,c.normalized) is not None]
    plans=[c for c in validated if c.capability.name=='execute_read_plan' and any(query_of(s.tool,s.arguments) is not None for s in c.arguments.steps)]
    if not direct and not plans: return validated,None,None
    rows=await account_rows(catalog,context,run,settings)
    mode,account=scope_from_text(run.original_request,rows)
    if mode=='ASK':
        pending=None
        if len(validated)==len(direct)==1 and direct[0].capability.name in TERMINAL_TOOLS and direct[0].normalized.get('completion')=='final':
            c=direct[0]
            # User's upcoming choice, not a model guess, owns account scope.
            args=apply_scope(c.capability.name,c.normalized,'ALL',replace_scope=True)
            pending=PendingTransaction(tool=c.capability.name,arguments=args)
        elif len(validated)==len(plans)==1:
            args=apply_scope('execute_read_plan',plans[0].normalized,'ALL',replace_scope=True)
            pending=PendingTransaction(tool='execute_read_plan',arguments=args)
        return validated,choice_block(rows,pending),'ASK'
    output=[]
    for c in validated:
        if c in direct:
            # Preserve requested filters; authoritative account scope is ANDed.
            output.append(validated_update(executor,c,apply_scope(c.capability.name,c.normalized,mode,account,replace_scope=not query_of(c.capability.name,c.normalized).get('cursor') and not c.parents)))
        elif c in plans:
            # Apply the same restriction to every transaction step before the
            # plan is run. Existing typed reference and DAG checks run again.
            raw=apply_scope(c.capability.name,c.normalized,mode,account)
            output.append(executor.validate(c.capability,raw))
        else: output.append(c)
    if len({c.fingerprint for c in output})!=len(output): raise ProviderError('REPEATED_TOOL_CALL')
    return output,None,mode


async def resume(block,body,bank,context,settings,run,*,record=None):
    from app.v3.domain.banking.access import authorize,select_entity
    from app.v3.domain.queries.fixture_view import semantic_view
    from ..agent.registry import banking_registry,CapabilityRegistry
    from ..agent.executor import ReadExecutor
    from ..agent.graph import ExecutionTrace
    from .informational import registry_entries,render_terminal
    authorize(context)
    pending=PendingTransaction.model_validate(block.analysis_request)
    chosen=next((o.label for o in block.options if o.option_id in body.selected),None)
    _,rows=semantic_view(bank['data'],context.customer_id,metadata=bank.get('workflow_data',{}))
    matches=[a for a in rows['accounts'] if a['alias']==chosen]
    if len(matches)!=int(chosen!=ALL_ACCOUNTS):
        raise InvalidInteraction('Account selection no longer available')
    account=matches[0] if matches else None
    class Reader:
        async def snapshot(self,ctx): authorize(ctx); return deepcopy(bank['data'])
        async def snapshot_with_metadata(self,ctx): authorize(ctx); return deepcopy(bank['data']),deepcopy(bank.get('workflow_data',{}))
        async def read(self,ctx,entity,**kwargs): return select_entity(ctx,await self.snapshot(ctx),entity,**kwargs)
    caps=banking_registry(Reader(),settings=settings)
    entries,_=registry_entries(caps,extended_eager=True)
    catalog=CapabilityRegistry(entries)
    # Count's normalized contract is the same computation as aggregate.
    name='aggregate_and_present' if pending.tool=='count_and_present' else pending.tool
    raw=apply_scope(name,pending.arguments,'ALL' if chosen==ALL_ACCOUNTS else 'ONE',account)
    async def capture(kind,payload):
        if record is not None and kind!='GRAPH_STARTED':
            await record(kind,payload)
    ex=ReadExecutor(context,run,settings,ExecutionTrace(capture))
    await ex.trace.emit('GRAPH_STARTED',{'node_id':'request','node_type':'USER_INTERACTION','name':'user_selection','status':'SUCCESS','parents':[]})
    call=ex.validate(catalog[name],raw)
    if name=='execute_read_plan':
        from .read_plan import execute_plan
        if len(call.arguments.steps)+1>min(settings.max_tool_calls,run.budget.max_tool_calls):
            raise ProviderError('TOOL_BUDGET')
        rendered=await execute_plan(call.arguments,ex,catalog,'request',context,run)
    else:
        result,_= (await ex.batch([call],'request'))[0]
        rendered=render_terminal(call,result,ex.observations,context,run)
    label='همه حساب‌ها' if chosen==ALL_ACCOUNTS else chosen
    heading=TextBlock(content='محدوده حساب: '+label)
    # Existing backend interaction commit stores validated blocks atomically;
    # no stale or unpersisted observation refs are included in its response.
    return replace(rendered,content=heading.content+'\n'+rendered.content,blocks=(heading,*rendered.blocks),proposal=None,observation_nodes=(),binding_count=0,displayed_rows=(),terminal_workflow=pending.tool)
