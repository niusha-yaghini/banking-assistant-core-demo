"""Explicit provider composition; never fall back to synthetic data."""
from dataclasses import dataclass
from app.v3.application.ports.banking import BankingReader, LocalTransactionalBank
from app.v3.application.ports.storage import StorageUnavailable


@dataclass(frozen=True)
class BankingProvider:
    reader: BankingReader
    local_transactions: LocalTransactionalBank | None = None
    remote: bool = False


def local_transactions(repository):
    if getattr(getattr(repository, 'settings', None), 'banking_provider', 'local_mock') != 'local_mock':
        raise StorageUnavailable('BANKING_PROVIDER_NOT_IMPLEMENTED')
    from .postgres import PostgresTransactionalBank
    return PostgresTransactionalBank()


def build_banking_provider(repository):
    if repository.settings.banking_provider == "omidbank":
        from .omidbank.reader import OmidBankReader
        return BankingProvider(OmidBankReader(repository.settings), remote=True)
    transactions = local_transactions(repository)
    from .postgres import PostgresBankingReader
    return BankingProvider(PostgresBankingReader(repository), transactions)


def financial_service(repository, banking=None):
    banking = banking or build_banking_provider(repository)
    if repository.settings.banking_provider == 'omidbank':
        from ..workflows.remote import OmidBankWorkflow
        if not banking.remote:
            raise StorageUnavailable('BANKING_PROVIDER_MISMATCH')
        if not hasattr(repository, '_omidbank_workflow'):
            repository._omidbank_workflow = OmidBankWorkflow(repository, banking.reader)
        return repository._omidbank_workflow
    from ..workflows.service import FinancialWorkflowService
    return FinancialWorkflowService(repository, banking.local_transactions)
