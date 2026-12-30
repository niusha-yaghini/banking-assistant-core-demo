"""Compose terminal workflows from the authorized primitive registry."""
from dataclasses import replace
from .informational import SPECS, _wrap, account_overview


def registry_entries(available, *, extended_eager=False, blocked=frozenset()):
    workflows={spec.name:_wrap(available[spec.primitive],spec) for spec in SPECS if spec.primitive in available}
    if not workflows:
        return list(available.values()), frozenset()
    if 'list_accounts' in available:
        workflows['account_overview']=account_overview(available['list_accounts'])
    from .analytical import NAMES
    for name in NAMES:
        if name in available: workflows[name]=replace(available[name],eager_schema=True)
    from .read_extensions import NAMES as EXTENDED_NAMES
    for name in EXTENDED_NAMES:
        if name in available: workflows[name]=replace(available[name],eager_schema=extended_eager)
    workflows = {n: c for n, c in workflows.items() if n not in blocked}
    from .read_plan import capability
    plan=capability(workflows)
    if plan is not None:
        # Large configured contexts can select the compact plan immediately.
        # Smaller contexts keep it discoverable. No natural-language routing.
        workflows[plan.name]=replace(plan,eager_schema=extended_eager)
    # First inference offers workflows, not competing primitive tools. Explicit
    # discovery is the escape hatch for genuinely unsupported/compound goals.
    return [replace(cap,eager_schema=False) for cap in available.values() if cap.name not in workflows] + list(workflows.values()), frozenset(n for n in workflows if n!='execute_read_plan')
