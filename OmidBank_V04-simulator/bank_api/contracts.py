"""Vendored contract reader. Its JSON registry is identical in both services."""
from __future__ import annotations
import copy
import json
import re
from pathlib import Path
from jsonschema import Draft202012Validator

CATALOG = json.loads((Path(__file__).resolve().parents[1] / 'contracts/operations.json').read_text(encoding='utf-8'))
OPERATIONS = {o['id']: o for o in CATALOG['operations']}
ENCRYPTED_SCHEMA = {'type':'object','properties':{'encryptedKey':{'type':'string','minLength':1},
                    'encryptedData':{'type':'string','minLength':1}},
                    'required':['encryptedKey','encryptedData'],'additionalProperties':False}
SENSITIVE = {'password','currentUsername','newUsername','pin','cvv2','otp','otpCode','expireYear','expireMonth','token','transactionToken','paymentToken','sejamToken'}

class ContractError(ValueError):
    pass

def validate(schema, value):
    error = next(Draft202012Validator(schema).iter_errors(value), None)
    if error:
        # Never use error.message: JSON Schema errors may contain secrets / PII.
        path = '.'.join(str(p) for p in error.absolute_path) or '$'
        raise ContractError(f'Invalid field {path} ({error.validator})')

def snake(name):
    return re.sub(r'(?<!^)(?=[A-Z])', '_', name).lower()

def tool_schema(operation):
    """Root snake_case, nested objects unchanged. Identity is host-bound, never trusted from an LLM."""
    def convert(schema):
        if 'oneOf' in schema:
            variants=[convert(s) for s in schema['oneOf']]
            props={k:v for s in variants for k,v in s['properties'].items()}
            return {'type':'object','properties':props,'required':['national_code'],
                    'additionalProperties':False,'oneOf':variants}
        out=copy.deepcopy(schema)
        out['properties']={snake(k):copy.deepcopy(v) for k,v in schema.get('properties',{}).items()}
        for k,v in schema.get('properties',{}).items():
            if k in SENSITIVE:
                out['properties'][snake(k)]['writeOnly']=True
                out['properties'][snake(k)]['description']='Sensitive: populate from trusted secure UI, not free-form model text.'
        out['properties']['national_code']={'type':'string','minLength':1,
            'description':'Authenticated customer identity. The AgenticAI gateway MUST bind this from the authenticated user, not the model.'}
        out['required']=list(dict.fromkeys([snake(k) for k in schema.get('required',[])]+['national_code']))
        return out
    return convert(operation['request_schema'])

def api_arguments(operation, arguments):
    schema=operation['request_schema']
    variants=schema.get('oneOf',[schema])
    mapping={snake(k):k for v in variants for k in v.get('properties',{})}
    return {mapping[k]:v for k,v in arguments.items() if k in mapping}

def routes():
    result={}
    for op in OPERATIONS.values():
        for route in [{'method':op['method'],'path':op['path']},*op['aliases']]:
            result.setdefault((route['method'],route['path']),[]).append(op)
    return result

def default_value(schema):
    """Synthetic response-shape fixtures only. Not a banking business implementation."""
    if 'const' in schema: return schema['const']
    if 'enum' in schema: return schema['enum'][0]
    if 'oneOf' in schema: return default_value(schema['oneOf'][0])
    if 'anyOf' in schema:
        if any(x.get('type')=='null' for x in schema['anyOf']): return None
        return default_value(schema['anyOf'][0])
    t=schema.get('type')
    if t=='object': return {k:default_value(v) for k,v in schema.get('properties',{}).items()}
    if t=='array': return []
    if t=='string': return ''
    if t in ('integer','number'): return 0
    if t=='boolean': return False
    return None
