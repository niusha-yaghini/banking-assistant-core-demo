"""Bounded HTTP callers use this parser to reject duplicate keys and non-finite floats."""
import json
import math


def loads(data):
    def pairs(items):
        result={}
        for key,value in items:
            if key in result:raise ValueError('Duplicate JSON object key')
            result[key]=value
        return result
    def number(text):
        value=float(text)
        if not math.isfinite(value):raise ValueError('Non-finite JSON number')
        return value
    def constant(_):raise ValueError('Invalid JSON constant')
    try:
        parsed=json.loads(data,object_pairs_hook=pairs,parse_float=number,parse_constant=constant)
        pending=[(parsed,0)]
        while pending:
            item,depth=pending.pop()
            if depth>64:raise ValueError('JSON nesting limit exceeded')
            if isinstance(item,dict):pending.extend((v,depth+1) for v in item.values())
            elif isinstance(item,list):pending.extend((v,depth+1) for v in item)
        return parsed
    except RecursionError:raise ValueError('JSON nesting limit exceeded') from None
