"""Bounded, declarative composition of approved read-only workflows.

A plan is validated before any step runs. References name earlier steps, not
provider-selected database IDs. Each step still passes the existing authorized
executor and response binder. No eval, arbitrary Python, financial writes or
execution retry is permitted here.
"""
from typing import Annotated, Literal
from pydantic import Field, model_validator, ValidationError
from ..contracts import Contract, Identifier, JsonObject, ValueReference
from ..agent.capabilities import Capability
from app.v3.domain.banking.access import PERMISSION
from app.v3.application.ports.llm import ProviderError

SOURCE='read-plan-proposal-v1'
ALLOWED=('query_and_present','aggregate_and_present','calculate_and_present','account_overview')


def combine_terminal_reads(calls, exposed):
    """Compile independent, advertised terminal outputs into one validated call.

    Leave mixed batches, intermediate reads, encoded arguments and unknown
    tools to the ordinary whole-batch validator. No user text is consulted.
    """
    if not 2<=len(calls)<=5:
        return None
    parts=[]
    for call in calls:
        fn=call.get('function') if isinstance(call,dict) else None
        if not isinstance(fn,dict) or not isinstance(fn.get('name'),str) or fn['name'] not in exposed:
            return None
        args=fn.get('arguments')
        if not isinstance(args,dict) or args.get('completion','final')!='final':
            return None
        parts.append((fn['name'],args))
    if all(name in ALLOWED for name,_ in parts) and 'execute_read_plan' in exposed:
        steps=[{'id':f'r{i}','tool':name,'arguments':args} for i,(name,args) in enumerate(parts)]
        return {'name':'execute_read_plan','arguments':{'steps':steps,'outputs':[s['id'] for s in steps]}}
    # Opposite directions over the exact same scope share one snapshot
    # and, if necessary, one server-issued question about the account.
    if len(parts)==2 and all(name=='compare_spending' for name,_ in parts):
        a,b=(dict(args) for _,args in parts)
        directions=(a.pop('direction',None),b.pop('direction',None))
        if directions in (('DEBIT','CREDIT'),('CREDIT','DEBIT')) and a==b:
            from .analytical import SpendingArguments
            try:
                for _,args in parts:
                    SpendingArguments.model_validate(args)
            except ValidationError:
                return None
            return {'name':'compare_spending','arguments':{**a,'direction':'BOTH'}}
    return None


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

class Accepted(Contract):
    source: Literal['read-plan-proposal-v1']=SOURCE
    status: Literal['PROPOSAL_VALIDATED']='PROPOSAL_VALIDATED'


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


def observation_refs(value):
    if isinstance(value,dict):
        if 'observation_id' in value:
            return [value['observation_id']]
        return [r for v in value.values() for r in observation_refs(v)]
    if isinstance(value,list): return [r for v in value for r in observation_refs(v)]
    return []


def normalize_outputs(raw, changes):
    """Resolve a unique tool label only for display, never for a dependency."""
    outputs,steps=raw.get('outputs'),raw.get('steps')
    if not isinstance(outputs,list) or not isinstance(steps,list) or not 1<=len(steps)<=5:
        return raw
    if any(not isinstance(s,dict) or not isinstance(s.get('id'),str) for s in steps):
        return raw
    ids={s['id'] for s in steps}
    resolved=list(outputs)
    for index,label in enumerate(outputs):
        if not isinstance(label,str) or label in ids:
            continue
        matches=[s['id'] for s in steps if s.get('tool')==label]
        if len(matches)==1:
            resolved[index]=matches[0]
            changes.append({'path':['outputs',index],'operation':'resolve_unique_output_tool',
                            'received_type':'string','normalized_type':'string'})
    return {**raw,'outputs':resolved}


def capability(catalog):
    if not all(name in catalog for name in ALLOWED[:3]): return None
    allowed=tuple(name for name in ALLOWED if name in catalog)
    def normalize(raw,changes):
        from ..agent.tool_validation import ToolArgumentError
        model=ReadPlan
        index=None
        try:
            plan=ReadPlan.model_validate(normalize_outputs(raw,changes))
            canonical=plan.model_dump(mode='json')
            earlier=set()
            for index,step in enumerate(plan.steps):
                if step.tool not in allowed: raise ValueError('Unregistered read step')
                cap=catalog[step.tool]
                args={**references(step.arguments,earlier),'completion':'final' if step.id in plan.outputs else 'continue'}
                normalized=cap.argument_normalizer(args,[]) if cap.argument_normalizer else args
                # Normalizers may decode JSON containers. Never allow them to
                # introduce a reference that was not present in the typed plan.
                if sorted(observation_refs(normalized))!=sorted(observation_refs(args)):
                    raise ValueError('Encoded observation references are not accepted')
                model=cap.arguments
                validated=model.model_validate(normalized)
                # Scope checks must see the same typed query the executor sees,
                # including JSON-encoded containers and flat aggregate fields.
                if step.tool in ('query_and_present','aggregate_and_present') and not observation_refs(normalized):
                    canonical['steps'][index]['arguments']=validated.model_dump(
                        mode='json',by_alias=True,exclude_none=True,exclude_unset=True,exclude={'completion'})
                earlier.add(step.id)
            return canonical
        except ValidationError as exc:
            error=ToolArgumentError(model.model_json_schema(),exc,'READ_PLAN')
            if index is not None:
                for issue in error.details['issues']:
                    issue['path']=['steps',index,'arguments',*issue['path']]
            raise error from None
        except (ValueError,KeyError,TypeError): raise ProviderError('INVALID_TOOL_CALL') from None
    def accept(context,args):
        context.require_access(context.scope,permissions=PERMISSION)
        return Accepted().model_dump(mode='json')
    def schema(_):
        # The existing query/aggregate contracts are advertised separately.
        return {'type':'object','required':['steps','outputs'],'additionalProperties':False,'properties':{
            'steps':{'type':'array','minItems':1,'maxItems':5,'items':{'type':'object','required':['id','tool','arguments'],'additionalProperties':False,
                'properties':{'id':{'type':'string','description':'Unique short ASCII alphanumeric key without spaces.'},'tool':{'enum':list(allowed)},'arguments':{'type':'object'}}}},
            'outputs':{'type':'array','minItems':1,'maxItems':5,'items':{'type':'string'}}}}
    return Capability('execute_read_plan',
        'Sole read-only call: up to five steps. query/aggregate: flat entity/filter/include/field/operation; calculate_and_present: ADD/SUBTRACT/MULTIPLY/DIVIDE/COMPARE, left ref, right ref or {phrase,unit}. refs={step_ref:earlier step id,path:[...]} (aggregate items,0,result_rial; query items,0,field). outputs lists exact step IDs to display. No payments.' + (' account_overview provides summary.total_balance_rial.' if 'account_overview' in allowed else ''),
        ReadPlan,accept,permissions=PERMISSION,source=SOURCE,result_schema=Accepted,node_type='WORKFLOW',
        argument_normalizer=normalize,model_schema_adapter=schema,eager_schema=False)


async def execute_plan(plan,executor,catalog,inference,context,run):
    from .informational import render_terminal
    from ..responses.binding import BoundResponse, render_response
    from dataclasses import replace
    # Run a ready layer in parallel using the bounded executor. Every call in
    # the layer is validated before dispatch. Later refs are materialized only
    # from successful same-run observations, never from model-supplied values.
    mapping={}; outputs={}; pending=list(plan.steps)
    while pending:
        ready=[]
        for step in pending:
            # The plan already proved that references point to earlier steps.
            deps=observation_refs(references(step.arguments,{s.id for s in plan.steps}))
            if set(deps)<=mapping.keys(): ready.append(step)
        if not ready: raise ProviderError('INVALID_TOOL_CALL')
        calls=[]; fingerprints=set()
        for step in ready:
            args=references(step.arguments,set(mapping),mapping)
            args['completion']='final' if step.id in plan.outputs else 'continue'
            call=executor.validate(catalog[step.tool],args)
            if call.fingerprint in fingerprints: raise ProviderError('REPEATED_TOOL_CALL')
            fingerprints.add(call.fingerprint); calls.append(call)
        results=await executor.batch(calls,inference)
        for step,call,(obs,_) in zip(ready,calls,results):
            mapping[step.id]=obs.observation_id
            if step.id in plan.outputs:
                outputs[step.id]=render_terminal(call,obs,executor.observations,context,run)
        completed={step.id for step in ready}
        pending=[step for step in pending if step.id not in completed]
    parts=[]
    for key in plan.outputs:
        if parts: parts.append({'display':'divider'})
        parts.extend(outputs[key].proposal['parts'])
    proposal=BoundResponse(kind='bound_response',parts=parts)
    rendered=render_response(proposal.model_dump_json(),executor.observations,context,run,banking_enabled=True)
    return replace(rendered,terminal_workflow='execute_read_plan')
