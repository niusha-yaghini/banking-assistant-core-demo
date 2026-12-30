"""Composition of the configured model, scoped reader and workflow adapters."""
from app.v3.application.ports.storage import StorageUnavailable
from app.v3.infrastructure.llm.provider import OllamaProvider, MockProvider
from app.v3.infrastructure.llm.vllm import VLLMProvider
from app.v3.application.agent.registry import banking_registry, CapabilityRegistry
from app.v3.application.agent.capabilities import initial_capabilities
from .banking import build_banking_provider, BankingProvider, build_workflow
from .postgres import PostgresRepository
from app.v3.application.data_access.service import SemanticBankingService
from app.v3.application.computation.engine import ComputationService
from app.v3.application.agent.scheduler import RunScheduler


def build_model(settings):
    if settings.intelligence_provider == "mock":
        return MockProvider()
    if settings.intelligence_provider == "vllm":
        return VLLMProvider(settings)
    if settings.intelligence_provider == "ollama":
        return OllamaProvider(settings)
    raise ValueError("UNSUPPORTED_MODEL_PROVIDER")


class AgentRuntime(RunScheduler):
    def __init__(self, settings, repository, provider=None, bank=None):
        if settings.banking_provider == "omidbank" and bank is not None:
            raise StorageUnavailable("BANKING_PROVIDER_MISMATCH")
        banking = None
        scoped = isinstance(repository, PostgresRepository) and bank is None
        if settings.mock_banking_enabled:
            if scoped:
                banking = repository.banking
            elif bank is not None:
                banking = BankingProvider(bank)
            else:
                banking = build_banking_provider(repository)
            if banking.remote != (settings.banking_provider == "omidbank"):
                raise StorageUnavailable("BANKING_PROVIDER_MISMATCH")

        self.bank = banking.reader if banking is not None else None
        self.semantic = self.computation = None
        financial = None
        if banking is not None:
            self.semantic = SemanticBankingService(self.bank, settings=settings)
            self.computation = ComputationService(self.semantic)
            capabilities = banking_registry(self.bank, service=self.semantic, computation=self.computation,
                                            settings=settings)
            if settings.financial_workflows_enabled and (banking.remote or banking.local_transactions is not None):
                financial = repository.workflow if scoped else build_workflow(repository, banking)
                capabilities = CapabilityRegistry([*capabilities.values(), financial.directory_capability()])
        else:
            capabilities = initial_capabilities()
        super().__init__(settings, repository, provider=provider if provider is not None else build_model(settings),
                         capabilities=capabilities, financial=financial,
                         preference_store=repository if isinstance(repository, PostgresRepository) else None)
