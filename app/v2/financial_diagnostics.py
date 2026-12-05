"""Request-local observations of the synchronous confirmation workflow."""

from contextvars import ContextVar


class FinancialDiagnostics:
    def __init__(self):
        self.data = {}
        self.current = None

    def begin(self, stage):
        self.current = stage

    def complete(self):
        self.data["last_completed_stage"] = self.current
        self.current = None

    def fail(self, category):
        self.data.setdefault("failure", {"stage": self.current, "category": category})
        self.current = None


active_confirmation: ContextVar[FinancialDiagnostics | None] = ContextVar(
    "active_financial_confirmation", default=None,
)
