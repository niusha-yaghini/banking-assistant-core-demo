"""One presentation of the authorized registry for settings and runtime."""
from dataclasses import dataclass, replace
from hashlib import sha256
from typing import Literal
from pydantic import Field
from ..preferences import Value, AgentPreferences, PreferenceSnapshot
from ..ports.storage import PreferenceStore, VersionConflict, StorageUnavailable
from ..responses.narration import enabled as narration_available
from ..workflows import routing, read_plan, presented_row
from ..workflows.catalog import registry_entries
from ..workflows.informational import SPECS
from app.v3.domain.financial.rules import PERMISSION
from .registry import CapabilityRegistry

# Localized metadata for the editor and lexical retrieval, never intent rules.
TITLES = {
    presented_row.NAME: "بازخوانی ردیف نمایش‌داده‌شده",
    "available_capabilities": "قابلیت‌های دستیار",
    "get_customer_profile": "مشخصات مشتری",
    "list_accounts": "فهرست حساب‌ها و موجودی",
    "list_cards": "فهرست کارت‌ها",
    "list_transactions": "گردش حساب و تراکنش‌ها",
    "list_loans": "فهرست وام‌ها و بدهی",
    "list_installments": "فهرست اقساط وام",
    "describe_banking_catalog": "معرفی داده‌های بانکی",
    "query_banking": "جست‌وجو و فیلتر داده‌های بانکی",
    "compute_banking": "محاسبات تجمیعی بانکی",
    "compute_values": "محاسبات عددی",
    "list_financial_drafts": "مشاهدهٔ پیش‌نویس‌های مالی",
    "query_and_present": "جست‌وجو و نمایش داده‌ها",
    "aggregate_and_present": "محاسبه و نمایش مجموع و میانگین",
    "count_and_present": "شمارش و نمایش نتایج",
    "calculate_and_present": "محاسبه و نمایش مقادیر",
    "account_overview": "نمای کلی موجودی حساب‌ها",
    "installment_affordability": "بررسی توان پرداخت اقساط",
    "compare_spending": "مقایسهٔ هزینه‌ها و واریزی‌ها",
    "compare_financial_totals": "مقایسهٔ بدهی و موجودی",
    "card_details": "جزئیات کارت و حساب متصل",
    "bank_details": "جزئیات حساب، سقف انتقال و وام",
    "execute_read_plan": "گزارش ترکیبی چندمرحله‌ای",
    "propose_task_change": "ثبت و تغییر کارهای گفت‌وگو",
    "propose_memory_note": "ثبت و حذف یادداشت",
    "recall_conversation": "بازیابی حافظهٔ همین گفت‌وگو",
    "prepare_ranked_installments": "پرداخت اقساط بر اساس اولویت",
    "prepare_conditional_transfer": "انتقال وجه مشروط",
    "prepare_transfer": "انتقال وجه",
    "prepare_installment_payment": "پرداخت قسط وام",
    "prepare_installment_funding": "تأمین کسری و پرداخت قسط",
    "prepare_sequence": "عملیات مالی زنجیره‌ای",
    "prepare_batch": "عملیات مالی گروهی",
}
MEMORY = ("propose_task_change", "propose_memory_note", "recall_conversation")
REQUIRES = {
    **{spec.name: (spec.primitive,) for spec in SPECS},
    presented_row.NAME: presented_row.REQUIRES,
    "account_overview": ("list_accounts",),
    "list_transactions": ("list_accounts",),
    "execute_read_plan": read_plan.ALLOWED[:3],
    "prepare_conditional_transfer": ("prepare_transfer",),
    "prepare_ranked_installments": ("prepare_installment_payment",),
    **{name: ("prepare_transfer", "prepare_installment_payment")
       for name in ("prepare_sequence", "prepare_batch", "prepare_installment_funding")},
}


def blocked_names(disabled):
    blocked = set(disabled)
    while extra := {name for name, deps in REQUIRES.items() if blocked.intersection(deps)} - blocked:
        blocked.update(extra)
    return blocked


def permits_resume(request, disabled):
    """A saved interaction can reference workflow steps that are no longer enabled."""
    if request.get("kind") != "transaction_scope":
        return "compare_spending" not in disabled
    required = {request["tool"], "list_accounts"}
    if request["tool"] == "execute_read_plan":
        required.update(step["tool"] for step in request["arguments"]["steps"])
    if request["tool"] == "count_and_present":
        required.add("aggregate_and_present")
    return required.isdisjoint(blocked_names(disabled))


@dataclass(frozen=True)
class Catalog:
    entries: CapabilityRegistry
    workflows: frozenset[str]
    preparations: frozenset[str]
    workflow_first: bool


def build_catalog(settings, available, permissions, financial, preferences, *, extra=(), active=None, presented=()):
    authorized = {c.name: c for c in available.values() if c.permissions <= permissions}
    blocked = blocked_names(preferences.disabled)
    large = settings.num_ctx >= 32768
    workflows = frozenset()
    entries = list(authorized.values())
    if settings.workflow_first_enabled:
        entries, workflows = registry_entries(authorized, extended_eager=large, blocked=blocked)
    # Disabling the last wrapper must never activate the legacy proposal path.
    first = settings.workflow_first_enabled and any(s.primitive in authorized for s in SPECS)
    preparations = []
    if first:
        extra = [replace(c, eager_schema=False) for c in extra]
        recall = next((cap for cap in extra if cap.name == 'recall_conversation'), None)
        if (presented and recall and 'query_and_present' in workflows and presented_row.NAME not in blocked
                and recall.permissions <= permissions):
            entries.append(presented_row.capability(recall, set(presented), eager=large))
            workflows = workflows | {presented_row.NAME}
        if financial and settings.financial_workflows_enabled and settings.mock_banking_enabled and PERMISSION <= permissions:
            preparations = [replace(c, eager_schema=True) if large and c.name == "prepare_conditional_transfer" else c
                            for c in routing.capabilities() if c.name not in blocked]
            if active is not None:
                deferred = {"count_and_present", "prepare_installment_funding"}
                if not large:
                    deferred.update({"prepare_ranked_installments", "installment_affordability", "compare_spending"})
                entries = [replace(c, eager_schema=False) if c.name in deferred else c for c in entries]
                preparations = [replace(c, eager_schema=False) if c.name in deferred else c for c in preparations]
                continuation = routing.continuation_capability(active)
                if continuation.name.replace("continue_", "prepare_") not in blocked:
                    preparations.append(continuation)
    if 'recall_conversation' in blocked:
        uses_rows = {'prepare_installment_payment', 'continue_installment_payment', 'prepare_sequence'}
        preparations = [routing.without_row_selection(c) if c.name in uses_rows else c for c in preparations]
    approved = CapabilityRegistry(c for c in [*entries, *preparations, *extra]
                                  if c.name not in blocked and c.permissions <= permissions)
    return Catalog(approved, workflows, frozenset(c.name for c in preparations), first)


class CatalogEntry(Value):
    name: str
    title: str
    group: Literal["tools", "workflows", "financial", "memory"]
    requires: tuple[str, ...]


class SettingsView(PreferenceSnapshot):
    scope: str
    catalog: tuple[CatalogEntry, ...]
    narration_available: bool
    fast_path_available: bool
    default_mode: str
    defaults: AgentPreferences = AgentPreferences()


class SettingsChange(PreferenceSnapshot):
    scope: str
    revision: int = Field(ge=0, le=2**53-1, strict=True)
    preferences: AgentPreferences


class AgentStudio:
    def __init__(self, store: PreferenceStore, settings, capabilities, financial):
        self.store = store
        self.settings = settings
        self.capabilities = capabilities
        self.financial = financial

    def catalog(self, session):
        data = build_catalog(self.settings, self.capabilities, session.permissions, self.financial, AgentPreferences())
        groups = {}
        for name in data.entries:
            if name in data.preparations:
                groups[name] = "financial"
            elif name in data.workflows or name == "execute_read_plan":
                groups[name] = "workflows"
            else:
                groups[name] = "tools"
        for name in MEMORY:
            if name == "recall_conversation" or "conversation.write" in session.permissions:
                groups[name] = "memory"
        if all(name in groups for name in presented_row.REQUIRES):
            groups[presented_row.NAME] = 'workflows'
        return tuple(CatalogEntry(name=n, title=TITLES.get(n, n), group=g, requires=REQUIRES.get(n, ()))
                     for n, g in groups.items())

    async def snapshot(self, principal):
        if self.store is None:
            return PreferenceSnapshot()
        return await self.store.load_preferences(principal)

    async def view(self, session, change=None):
        if self.store is None:
            raise StorageUnavailable("PREFERENCES_UNAVAILABLE")
        entries = self.catalog(session)
        names = {item.name for item in entries}
        # Prevent a stale editor in another tab from writing to a switched account.
        scope = sha256(("agent-settings/" + session.session_id).encode()).hexdigest()
        if change is not None:
            prefs = change.preferences
            if change.scope != scope:
                raise VersionConflict("SESSION_CHANGED")
            if (set(prefs.disabled + prefs.pinned) - names
                    or blocked_names(prefs.disabled).intersection(prefs.pinned)):
                raise ValueError("Invalid catalog selection")
            snapshot = await self.store.save_preferences(session, change.revision, prefs)
        else:
            snapshot = await self.snapshot(session)
        prefs = snapshot.preferences
        visible = prefs.model_copy(update={key: tuple(n for n in getattr(prefs, key) if n in names)
                                           for key in ("disabled", "pinned")})
        return SettingsView(revision=snapshot.revision, preferences=visible, scope=scope, catalog=entries,
                            narration_available=narration_available(self.settings),
                            fast_path_available=self.financial and self.settings.interaction_fast_path_enabled,
                            default_mode=self.settings.tool_catalog_mode)
