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
from ..banking.fixtures import PERMISSION
from ..intelligence.provider import ProviderError

SOURCE='read-plan-proposal-v1'
ALLOWED=('query_and_present','aggregate_and_present','calculate_and_present')

class Step(Contract):
    id: Identifier
    tool: Literal['query_and_present','aggregate_and_present','calculate_and_present']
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


def capability(catalog):
    if not all(name in catalog for name in ALLOWED): return None
    def normalize(raw,changes):
        try:
            plan=ReadPlan.model_validate(raw)
            earlier=set()
            for step in plan.steps:
                cap=catalog[step.tool]
                args={**references(step.arguments,earlier),'completion':'final' if step.id in plan.outputs else 'continue'}
                normalized=cap.argument_normalizer(args,[]) if cap.argument_normalizer else args
                # Normalizers may decode JSON containers. Never allow them to
                # introduce a reference that was not present in the typed plan.
                if sorted(observation_refs(normalized))!=sorted(observation_refs(args)):
                    raise ValueError('Encoded observation references are not accepted')
                cap.arguments.model_validate(normalized)
                earlier.add(step.id)
            return raw
        except (ValueError,ValidationError,KeyError,TypeError): raise ProviderError('INVALID_TOOL_CALL') from None
    def accept(context,args):
        context.require_access(context.scope,permissions=PERMISSION)
        return Accepted().model_dump(mode='json')
    def schema(_):
        # The existing query/aggregate contracts are advertised separately.
        return {'type':'object','required':['steps','outputs'],'additionalProperties':False,'properties':{
            'steps':{'type':'array','minItems':1,'maxItems':5,'items':{'type':'object','required':['id','tool','arguments'],'additionalProperties':False,
                'properties':{'id':{'type':'string'},'tool':{'enum':list(ALLOWED)},'arguments':{'type':'object'}}}},
            'outputs':{'type':'array','minItems':1,'maxItems':5,'items':{'type':'string'}}}}
    return Capability('execute_read_plan',
        'Compose up to five read workflows. Step arguments use their contracts; refs {step_ref: earlier step id,path:[...]} resolve after that step. calculate_and_present supports ADD/SUBTRACT/MULTIPLY/DIVIDE/COMPARE with left ref and right ref or {phrase,unit}. outputs lists steps to display. Never prepare payments.',
        ReadPlan,accept,permissions=PERMISSION,source=SOURCE,result_schema=Accepted,node_type='WORKFLOW',
        argument_normalizer=normalize,model_schema_adapter=schema,eager_schema=False)


async def execute_plan(plan,executor,catalog,inference,context,run):
    from .informational import render_terminal
    from ..responses.binding import BoundResponse, render_response
    from dataclasses import replace
    mapping={}; outputs={}
    for step in plan.steps:
        # Reference and strict semantic validation happen again on actual data.
        args=references(step.arguments,set(mapping),mapping)
        args['completion']='final' if step.id in plan.outputs else 'continue'
        call=executor.validate(catalog[step.tool],args)
        obs,_=await executor.invoke(call,inference)
        mapping[step.id]=obs.observation_id
        if step.id in plan.outputs:
            outputs[step.id]=render_terminal(call,obs,executor.observations,context,run)
    parts=[]
    for key in plan.outputs:
        if parts: parts.append({'display':'divider'})
        parts.extend(outputs[key].proposal['parts'])
    proposal=BoundResponse(kind='bound_response',parts=parts)
    rendered=render_response(proposal.model_dump_json(),executor.observations,context,run,banking_enabled=True)
    return replace(rendered,terminal_workflow='execute_read_plan')
