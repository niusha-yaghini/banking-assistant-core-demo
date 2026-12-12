"""Explicit provider composition; never fall back to synthetic data."""
from dataclasses import dataclass
from .ports import BankingReader, LocalTransactionalBank
from ..storage.ports import StorageUnavailable


@dataclass(frozen=True)
class BankingProvider:
    reader: BankingReader
    local_transactions: LocalTransactionalBank | None = None


def local_transactions(repository):
    if getattr(getattr(repository, 'settings', None), 'banking_provider', 'local_mock') != 'local_mock':
        raise StorageUnavailable('BANKING_PROVIDER_NOT_IMPLEMENTED')
    from .postgres import PostgresTransactionalBank
    return PostgresTransactionalBank()


def build_banking_provider(repository):
    if repository.settings.banking_provider == "omidbank":
        from .omidbank.reader import OmidBankReader
        return BankingProvider(OmidBankReader(repository.settings))
    transactions = local_transactions(repository)
    from .postgres import PostgresBankingReader
    return BankingProvider(PostgresBankingReader(repository), transactions)
