"""Explicit provider composition; never fall back to synthetic data."""
from dataclasses import dataclass
from ..storage.financial_ledger import PostgresLedger
from app.v3.application.ports.banking import BankingReader, LocalTransactionalBank
from app.v3.application.ports.storage import StorageUnavailable


@dataclass(frozen=True)
class BankingProvider:
    reader: BankingReader
    local_transactions: LocalTransactionalBank | None = None
    remote: bool = False

    async def interaction_snapshot(self, conn, context):
        if self.remote:
            data, metadata = await self.reader.snapshot_with_metadata(context)
            return {'data': data, 'workflow_data': metadata}
        if self.local_transactions is None:
            raise StorageUnavailable('BANKING_PROVIDER_MISMATCH')
        return await self.local_transactions.load(conn, context)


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


def local_workflow(repository, bank=None):
    from ..workflows.service import FinancialWorkflowService
    transactions = local_transactions(repository) if bank is None else bank
    return FinancialWorkflowService(repository, transactions, PostgresLedger())


def financial_service(repository, banking=None):
    banking = banking or build_banking_provider(repository)
    if repository.settings.banking_provider == 'omidbank':
        from ..workflows.remote import OmidBankWorkflow
        if not banking.remote:
            raise StorageUnavailable('BANKING_PROVIDER_MISMATCH')
        if not hasattr(repository, '_omidbank_workflow'):
            from .omidbank.workflow_bank import WorkflowBank
            from .omidbank.dispatch import RemoteDispatch
            ledger = PostgresLedger()
            repository._omidbank_workflow = OmidBankWorkflow(
                repository, WorkflowBank(banking.reader), ledger, RemoteDispatch(repository, ledger))
        return repository._omidbank_workflow
    if banking.remote:
        raise StorageUnavailable('BANKING_PROVIDER_MISMATCH')
    return local_workflow(repository, banking.local_transactions)
