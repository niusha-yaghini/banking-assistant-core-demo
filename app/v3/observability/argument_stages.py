"""Bounded MOCK diagnostics: no free text, identifiers or monetary values."""
import json

_FIELDS = frozenset(('kind','source_alias','target_alias','loan_alias','amount','amount_phrase',
    'scale','unit','transfer_method','source_from_previous','selector','due_date','row_number',
    'count','order','steps'))
_ENUMS = frozenset(('TRANSFER','PAY_INSTALLMENT','SOURCE','DESTINATION','IRR','TOMAN',
    'UNIT','THOUSAND','MILLION','BILLION','AMBIGUOUS','FIRST_UNPAID','EXACT_DUE_DATE','ASC','DESC'))


def shape(value, depth=0):
    if depth>5: return 'OMITTED_DEPTH'
    if isinstance(value,dict):
        return {k:shape(v,depth+1) for k,v in value.items() if k in _FIELDS}
    if isinstance(value,list): return [shape(v,depth+1) for v in value[:5]]
    if value is None: return 'NULL'
    if isinstance(value,str): return value if value in _ENUMS else ('TEXT_PRESENT' if value else 'EMPTY')
    if type(value) is int: return 'INTEGER_PRESENT'
    return 'PRESENT'


def changed(before,after):
    if not isinstance(before,dict) or not isinstance(after,dict): return []
    return sorted(k for k in _FIELDS if k in before or k in after if before.get(k)!=after.get(k))


def model_stages(raw, validated, resolved):
    # Decode only for diagnostics, after the normal validator accepted the call.
    if isinstance(raw,str):
        try: raw=json.loads(raw)
        except (ValueError,TypeError): raw=None
    result={'MODEL_ARGUMENTS':shape(raw), 'VALIDATED_ARGUMENTS':shape(validated),
            'RESOLVED_ARGUMENTS':shape(resolved), 'changed_fields':changed(raw,validated)}
    if isinstance(raw,dict) and isinstance(raw.get('steps'),list) and isinstance(validated.get('steps'),list):
        result['step_changes']=[{'step_index':i,'changed_fields':changed(a,b)} for i,(a,b) in enumerate(zip(raw['steps'][:5],validated['steps'][:5]))]
    return result


def grounding_stage(before,after,rows,step_index=None):
    from app.v3.domain.financial.transfer_slots import matching_aliases
    a=before.model_dump(exclude_none=True); b=after.model_dump(exclude_none=True)
    tables={'source_alias':rows['accounts']+rows['cards'],
            'target_alias':rows['accounts']+rows['cards']+rows['destinations']}
    return {'step_index':step_index,'before':shape(a),'GROUNDED_ARGUMENTS':shape(b),
            'changed_fields':changed(a,b),'alias_matches':{key:{'before':len(matching_aliases(items,a.get(key))),
                'after':len(matching_aliases(items,b.get(key)))} for key,items in tables.items()}}
