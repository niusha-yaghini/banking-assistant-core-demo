"""Resolve a transfer's funding identity separately from its execution rail.

Only scoped banking inventory is authoritative. A retained reference is not
an authorization, and a linked resource must remain owned and eligible.
"""
from .banking import transfer_source_type
from .banking_models import Card
from .reference_resolution import (
    NeedInput, explicit_source_type, matching_references, reference_options,
    require_reference, source_candidates,
)
from .state import FundingIdentity, PendingInput
from .tools import ToolResultStatus


def identity_from_resource(reference, resource):
    card = isinstance(resource, Card)
    return FundingIdentity(reference=reference, resource_type="card" if card else "account",
                           resource_id=resource.card_id if card else resource.account_id,
                           account_id=resource.account_id)


def _type(item):
    return "card" if isinstance(item.record, Card) else "account"


def resolve_initial_source(bank, request, method, reference, *, diagnostics=None):
    """Resolve a newly supplied source using the same scope in all phases."""
    scope = transfer_source_type(method) if method else (explicit_source_type(reference) if reference else None)
    inventory = source_candidates(bank, request, None, linked_cards=True)
    candidates = [item for item in inventory if scope is None or _type(item) == scope]
    if reference is not None and scope is not None:
        qualifier = explicit_source_type(reference)
        other = [item for item in inventory if _type(item) != scope]
        opposite = "account" if scope == "card" else "card"
        other_matches = matching_references(reference, other, source_type=opposite)
        scoped_matches = matching_references(reference, candidates, source_type=scope)
        incompatible = (qualifier not in (None, scope)
                        or any(match == "identifier" for _, match in other_matches.values())
                        or (qualifier is None and bool(other_matches) and not scoped_matches))
        if incompatible:
            raise NeedInput(PendingInput(field="source", reason="INCOMPATIBLE_FUNDING_SOURCE",
                                         options=reference_options(candidates)), ToolResultStatus.NEEDS_CLARIFICATION)
    return require_reference("source", reference, candidates, source_type=scope,
                             selectable_only=True, diagnostics=diagnostics)


def resolve_funding_identity(bank, request, reference, method):
    """Resolve a candidate even when unrelated parameters are missing or invalid."""
    if reference is None:
        return None
    try:
        resource = resolve_initial_source(bank, request, method, reference)
    except NeedInput:
        return None
    return identity_from_resource(reference, resource)


def resolve_execution_source(bank, request, identity, method, *, allow_linked, diagnostics):
    """Project a known funding identity onto the current rail, or ask explicitly."""
    scope = transfer_source_type(method)
    inventory = source_candidates(bank, request, None, linked_cards=True)
    candidates = [item for item in inventory if _type(item) == scope]
    origins = [item for item in inventory if _type(item) == identity.resource_type]
    origin = next((item for item in origins if item.identifier == identity.resource_id
                   and item.record.account_id == identity.account_id), None)
    if origin is None or not origin.selectable:
        reason = "INELIGIBLE_REFERENCE"
        choices = candidates
    elif scope == identity.resource_type:
        return require_reference("source", identity.resource_id, candidates, source_type=scope,
                                 selectable_only=True, diagnostics=diagnostics)
    elif allow_linked:
        choices = [item for item in candidates if item.selectable and item.record.account_id == identity.account_id]
        if len(choices) == 1:
            return require_reference("source", choices[0].identifier, candidates, source_type=scope,
                                     selectable_only=True, diagnostics=diagnostics)
        reason = "AMBIGUOUS_REFERENCE" if choices else "INCOMPATIBLE_FUNDING_SOURCE"
        if not choices:
            choices = candidates
    else:
        reason = "INCOMPATIBLE_FUNDING_SOURCE"
        choices = candidates
    raise NeedInput(PendingInput(field="source", reason=reason, options=reference_options(choices)),
                    ToolResultStatus.NEEDS_CLARIFICATION)
