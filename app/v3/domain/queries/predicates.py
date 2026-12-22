"""Evaluate validated predicates consistently for queries and financial conditions."""
import operator
from .contracts import Predicate
from .catalog import installment_status_field, INSTALLMENT_STATUS_GROUPS


def _matches(row,node,entity=None,includes=()):
    if node is None: return True
    if not isinstance(node,Predicate):
        values=(_matches(row,child,entity,includes) for child in node.children)
        return all(values) if node.op=='AND' else any(values)
    actual=row[node.field]; value=node.value
    if node.op=='IS_NULL': return actual is None
    if actual is None: return False
    if entity and node.op in ('EQ','NE','IN') and installment_status_field(entity,node.field,includes):
        operands=value if node.op=='IN' else [value]
        members={member for operand in operands for member in INSTALLMENT_STATUS_GROUPS.get(operand,(operand,))}
        return actual not in members if node.op=='NE' else actual in members
    if node.op=='IN': return actual in value
    if node.op in ('BETWEEN','IN_PERIOD'): return value[0]<=actual<=value[1]
    return {'EQ':operator.eq,'NE':operator.ne,'GT':operator.gt,'GTE':operator.ge,'LT':operator.lt,'LTE':operator.le}[node.op](actual,value)
