"""Conservative explicit-constraint coverage checks, not text-to-tool routing.

The model still selects tools. A narrowly supported conditional money clause
must not disappear into an unconditional transfer or a terminal balance read.
Unrecognized free-form goals are not claimed to be fully validated here.
"""
import re
from .conditional_transfer import _COMPARISONS
from app.v3.domain.financial.transfer_slots import _MONEY, _literal


def conditional_money_clause(text):
    from app.v3.domain.financial.aliases import alias_key
    text=alias_key(text)
    amounts=[m for m in _MONEY.finditer(text) if m['unit']]
    if len(amounts)<2: return False
    for a in amounts[:-1]:
        before=text[:a.start()].rstrip()
        if (re.search(r'(?<!\w)اگر(?!\w)',before)
                and any(before.endswith(p) for phrases in _COMPARISONS.values() for p in phrases)
                and any(_literal(a)!=_literal(b) for b in amounts if b.start()>a.end())):
            return True
    return False


def lost_condition(call,text):
    if not conditional_money_clause(text): return False
    name=call.capability.name; args=call.normalized
    if name in ('prepare_transfer','prepare_sequence'): return True
    if name=='prepare_batch':
        # An unconditional batch does not preserve the explicit condition.
        return not any(m.get('condition') for m in (args.get('members') or []) ) and not args.get('condition')
    if args.get('completion')!='final': return False
    if name=='account_overview': return True
    if name in ('query_and_present','aggregate_and_present','count_and_present'):
        return args.get('query',args).get('entity') in ('accounts','cards','balances')
    return False
