"""Bind deterministic text selections to the exact displayed draft projection."""
from dataclasses import dataclass
from app.v3.domain.financial.domain import digest
from ..interactions.fast_path import resolve


def choice_token(row, step):
    if (not step or step.get('input_kind') or step.get('slot')=='ranked_selection'
            or not step.get('options') or any(not o.get('changes') for o in step['options'])):
        return None
    return digest({'operation_id':row['operation_id'],'revision':row['revision'],'step':step})


@dataclass(frozen=True)
class TextChoice:
    operation_id: str
    revision: int
    token: str
    changes: dict
    rule: str


def match(row, step, token, text):
    current=choice_token(row,step)
    if not current: return 'STALE',None
    result=resolve(text,step['options'])
    if result.status=='NO_MATCH': return 'NO_MATCH',None
    if current!=token: return 'STALE',None
    if result.status!='RESOLVED': return result.status,None
    changes=step['options'][result.indices[0]]['changes']
    if set(changes)&{'destination_input','destination_reference','ranked_selection'}:
        return 'NO_MATCH',None
    return 'RESOLVED',TextChoice(row['operation_id'],row['revision'],token,changes,result.rule)
