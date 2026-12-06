"""Deterministic implementation of the internal synthetic BankingService."""

from datetime import UTC, datetime
from hashlib import sha256
from typing import TypeVar
from uuid import uuid4

from pydantic import ValidationError

from .banking import (
    AuthorizedExecution, BankingError, ExecutionOutcome, ExecutionQuote, ExecutionStatus,
    InstallmentExecutionArguments, TransferExecutionArguments, transfer_destination_compatible, transfer_source_type,
)
from .banking_fixtures import Scenario, TimeoutPhase, make_bank_seed
from .banking_details import ResourceDetails
from .banking_models import (
    Account, Card, ExternalDestination, HistoricalTransaction, Installment, InternalDestination, Loan, Posting, Recipient,
    RegisteredDestination, SimulatorPolicy, Transaction,
)
from .banking_store import BankingDataStore, BankingState, IdempotencyRecord
from .contracts import BalanceScope, Contract, DestinationType, ErrorCategory, RequestContext, StructuredError, TransferMethod
from .destination_collection import masked_destination_identifier, validate_destination_identifier
from .persian_text import reference_key
from .transaction_history import LedgerEvent, LedgerMovement


_ID_ALPHABET = str.maketrans("0123456789abcdef", "abcdefghijklmnop")


def _error(code: str, message: str, category: ErrorCategory = ErrorCategory.BUSINESS_ERROR) -> BankingError:
    return BankingError(StructuredError(category=category, code=code, message=message))


def _unavailable_resource() -> BankingError:
    return _error("RESOURCE_UNAVAILABLE", "The banking resource is unavailable to this customer.")


RecordT = TypeVar("RecordT", bound=Contract)


def _validated_record(value: object, model: type[RecordT]) -> RecordT:
    if isinstance(value, model):
        try:
            return model.model_validate(value.model_dump())
        except ValidationError:
            pass
    raise _error("INVALID_BANKING_ARGUMENTS", "The internal banking arguments are invalid.", ErrorCategory.INVALID_ARGUMENTS)


class BankingSimulator:
    def __init__(
        self, store: BankingDataStore, *, policy: SimulatorPolicy | None = None,
        scenario: Scenario = Scenario.NORMAL, timeout_phase: TimeoutPhase = TimeoutPhase.AFTER_COMMIT,
    ) -> None:
        if not isinstance(scenario, Scenario) or not isinstance(timeout_phase, TimeoutPhase):
            raise ValueError("Select a defined simulator scenario and timeout phase.")
        self._store = store
        self._policy = policy or SimulatorPolicy()
        self._scenario = scenario
        self._timeout_phase = timeout_phase

    @classmethod
    def from_scenario(
        cls, scenario: Scenario = Scenario.NORMAL, *, policy: SimulatorPolicy | None = None,
        timeout_phase: TimeoutPhase = TimeoutPhase.AFTER_COMMIT,
    ) -> "BankingSimulator":
        return cls(BankingDataStore(make_bank_seed(scenario)), scenario=scenario,
                   policy=policy, timeout_phase=timeout_phase)

    def _available(self) -> None:
        if self._scenario == Scenario.API_FAILURE:
            raise _error("SERVICE_UNAVAILABLE", "The synthetic banking service is unavailable.",
                         ErrorCategory.FINANCIAL_EXECUTION_ERROR)

    @staticmethod
    def _check_customer(state: BankingState, context: RequestContext) -> None:
        customer = state.customers.get(context.customer_id)
        if customer is None:
            raise _error("UNKNOWN_CUSTOMER", "The trusted banking customer is unavailable.")
        if customer.status != "ACTIVE":
            raise _error("CUSTOMER_RESTRICTED", "The customer is restricted.")

    def _read(self, context: RequestContext) -> BankingState:
        self._available()
        state = self._store.snapshot()
        self._check_customer(state, context)
        return state

    @staticmethod
    def _account(state: BankingState, context: RequestContext, account_id: str) -> Account:
        account = state.accounts.get(account_id)
        if account is None or account.customer_id != context.customer_id:
            raise _unavailable_resource()
        if account.status != "ACTIVE":
            raise _error("ACCOUNT_RESTRICTED", "The account is restricted.")
        return account

    @staticmethod
    def _loan(state: BankingState, context: RequestContext, loan_id: str) -> Loan:
        loan = state.loans.get(loan_id)
        if loan is None or loan.customer_id != context.customer_id:
            raise _unavailable_resource()
        return loan

    def get_customer_accounts(self, context: RequestContext) -> tuple[Account, ...]:
        return tuple(item for item in self._read(context).accounts.values() if item.customer_id == context.customer_id)

    def get_customer_cards(self, context: RequestContext) -> tuple[Card, ...]:
        state = self._read(context)
        return tuple(item for item in state.cards.values()
                     if state.accounts[item.account_id].customer_id == context.customer_id)

    def get_account_balance(self, context: RequestContext, account_id: str) -> int:
        return self._account(self._read(context), context, account_id).available_balance_rial

    def get_balance_resources(self, context: RequestContext, scope: BalanceScope):
        state = self._read(context)
        owned = {item.account_id: item for item in state.accounts.values() if item.customer_id == context.customer_id}
        active = {key: item for key, item in owned.items() if item.status == "ACTIVE"}
        cards = tuple(item for item in state.cards.values() if scope != "account" and item.account_id in owned)
        eligible_cards = tuple(item for item in cards if item.status == "ACTIVE" and item.account_id in active)
        excluded = (len(owned) - len(active) if scope != "card" else 0) + len(cards) - len(eligible_cards)
        linked = {item.account_id for item in eligible_cards}
        accounts = tuple(item for key, item in active.items() if scope != "card" or key in linked)
        return accounts, eligible_cards, excluded

    def get_card_balance(self, context: RequestContext, card_id: str) -> int:
        state = self._read(context)
        return self._account(state, context, self._card(state, context, card_id).account_id).available_balance_rial

    def get_resource_details(self, context: RequestContext, source_id: str, source_type: str) -> ResourceDetails:
        """Return only customer-owned, eligible synthetic resources and their linked account."""
        state = self._read(context)
        card = self._card(state, context, source_id) if source_type == "card" else None
        if source_type not in {"card", "account"}:
            raise _unavailable_resource()
        account = self._account(state, context, card.account_id if card else source_id)
        return ResourceDetails(
            source_type=source_type, source_label=card.alias if card else account.alias,
            card_number=card.card_number if card else None, cvv2=card.cvv2 if card else None,
            expiry_date=card.expiry_date if card else None, account_number=account.account_number,
            iban=account.iban, balance_rial=account.balance_rial,
        )

    @staticmethod
    def _card(state: BankingState, context: RequestContext, card_id: str) -> Card:
        card = state.cards.get(card_id)
        if card is None or state.accounts[card.account_id].customer_id != context.customer_id:
            raise _unavailable_resource()
        if card.status != "ACTIVE":
            raise _error("CARD_BLOCKED", "The card is blocked.")
        return card

    def _debit_account(
        self, state: BankingState, context: RequestContext, args: TransferExecutionArguments | InstallmentExecutionArguments,
    ) -> Account:
        account = self._account(state, context, args.source_account_id)
        if args.source_card_id is not None and self._card(state, context, args.source_card_id).account_id != account.account_id:
            raise _unavailable_resource()
        return account

    def get_customer_recipients(self, context: RequestContext) -> tuple[Recipient, ...]:
        state = self._read(context)
        return tuple(item.model_copy(update={"registered_destinations": tuple(
            destination.model_copy(update={"active": self.destination_available(state, destination)})
            for destination in item.destinations()
        )}) for item in state.recipients.values() if item.customer_id == context.customer_id)

    def get_customer_transactions(self, context: RequestContext) -> tuple[LedgerEvent, ...]:
        state = self._read(context)
        return self.transaction_events(state, context.customer_id)

    @staticmethod
    def transaction_events(state: BankingState, customer_id: str) -> tuple[LedgerEvent, ...]:
        accounts = {item.account_id: item for item in state.accounts.values() if item.customer_id == customer_id}
        events = []
        for entry in state.transactions.values():
            account_postings = [item for item in entry.postings if item.kind == "ACCOUNT"]
            owned = [item for item in account_postings if item.reference in accounts]
            if not owned:
                continue
            if isinstance(entry, HistoricalTransaction):
                description = entry.description
                card_ids = entry.card_ids
            else:
                args = entry.operation.arguments
                description = "پرداخت قسط" if isinstance(args, InstallmentExecutionArguments) else "انتقال وجه"
                card_ids = (args.source_card_id,) if args.source_card_id else ()
                if isinstance(args, TransferExecutionArguments) and args.destination_reference_id:
                    recipient = state.recipients.get(args.destination_id)
                    target = next((item for item in recipient.destinations()
                                   if item.reference_id == args.destination_reference_id
                                   and item.binding() == args.destination_binding), None) if recipient else None
                    if target and target.card_id:
                        card_ids += (target.card_id,)
            cards = {state.cards[key].account_id: state.cards[key] for key in card_ids if key in state.cards}
            movements = []
            for posting in owned:
                card = cards.get(posting.reference)
                movements.append(LedgerMovement(
                    account_id=posting.reference, card_id=card.card_id if card else None,
                    amount_rial=posting.delta_rial,
                    source_label=f"{card.alias} · {card.masked_reference}" if card else accounts[posting.reference].alias,
                ))
            internal = (len(owned) == len(account_postings)
                        and any(item.delta_rial > 0 for item in owned)
                        and any(item.delta_rial < 0 for item in owned))
            events.append(LedgerEvent(transaction_id=entry.transaction_id, committed_at=entry.committed_at,
                                      description=description, movements=tuple(movements), internal=internal))
        return tuple(sorted(events, key=lambda item: (item.committed_at, item.transaction_id), reverse=True))

    def register_destination(self, context: RequestContext, *, recipient_id: str | None, name: str,
                             kind: DestinationType, identifier: str) -> RegisteredDestination:
        self._available()
        normalized = validate_destination_identifier(
            kind, identifier, self._policy.destination_account_pattern,
            strict=self._policy.strict_destination_validation,
        )
        if normalized is None:
            raise _error("INVALID_DESTINATION_DETAILS", "The synthetic destination format is invalid.")
        fingerprint = sha256(f"{context.customer_id}:{kind}:{normalized}".encode()).hexdigest()
        settlement = ExternalDestination(reference=f"SYN-REGISTERED-{fingerprint}")
        destination = RegisteredDestination(
            reference_id="SYN-DEST-X" + uuid4().hex.translate(_ID_ALPHABET),
            destination_type=kind, settlement=settlement,
            masked_reference=masked_destination_identifier(normalized),
        )
        with self._store.transaction() as state:
            self._check_customer(state, context)
            owned = [item for item in state.recipients.values() if item.customer_id == context.customer_id]
            if any(target.settlement == settlement for item in owned for target in item.destinations()):
                raise _error("DUPLICATE_DESTINATION", "This identifier is already registered for this customer.")
            if recipient_id is None:
                if any(reference_key(item.name) == reference_key(name) for item in owned):
                    raise _error("RECIPIENT_REGISTRATION_CONFLICT", "The recipient list changed. Select the recipient again.")
                recipient_id = "SYN-RECIPIENT-X" + uuid4().hex.translate(_ID_ALPHABET)
                recipient = Recipient(recipient_id=recipient_id, customer_id=context.customer_id,
                                      name=name, destination=settlement, registered_destinations=(destination,))
            else:
                recipient = state.recipients.get(recipient_id)
                if recipient is None or recipient.customer_id != context.customer_id or not recipient.active:
                    raise _unavailable_resource()
                recipient = recipient.model_copy(update={
                    "registered_destinations": (*recipient.destinations(), destination),
                })
            state.recipients[recipient.recipient_id] = recipient
        return destination

    @staticmethod
    def destination_available(state, destination):
        if not destination.active:
            return False
        if not isinstance(destination.settlement, InternalDestination):
            return True
        account = state.accounts.get(destination.settlement.account_id)
        if account is None or account.status != "ACTIVE":
            return False
        if destination.card_id is None:
            return True
        card = state.cards.get(destination.card_id)
        return bool(card and card.status == "ACTIVE" and card.account_id == account.account_id)

    def get_customer_loans(self, context: RequestContext) -> tuple[Loan, ...]:
        return tuple(item for item in self._read(context).loans.values() if item.customer_id == context.customer_id)

    def get_customer_loan_records(self, context: RequestContext) -> tuple[tuple[Loan, ...], tuple[Installment, ...]]:
        state = self._read(context)
        loans = {item.loan_id: item for item in state.loans.values() if item.customer_id == context.customer_id}
        installments = sorted(
            (item for item in state.installments.values() if item.loan_id in loans),
            key=lambda item: (item.due_date, item.installment_id),
        )
        return tuple(loans.values()), tuple(installments)

    def get_loan_installments(self, context: RequestContext, loan_id: str) -> tuple[Installment, ...]:
        state = self._read(context)
        self._loan(state, context, loan_id)
        return tuple(sorted(
            (item for item in state.installments.values() if item.loan_id == loan_id),
            key=lambda item: (item.due_date, item.installment_id),
        ))

    def get_transaction_status(
        self, context: RequestContext, *, transaction_id: str | None = None, idempotency_key: str | None = None,
        reconciliation_id: str | None = None,
    ) -> ExecutionOutcome:
        if sum(value is not None for value in (transaction_id, idempotency_key, reconciliation_id)) != 1:
            raise _error("INVALID_CORRELATION", "Supply exactly one execution reference.", ErrorCategory.INVALID_ARGUMENTS)
        state = self._read(context)
        if idempotency_key is not None:
            record = state.idempotency.get((context.customer_id, idempotency_key))
            if record is not None:
                return record.outcome
        for receipt in state.transactions.values():
            if isinstance(receipt, Transaction) and receipt.customer_id == context.customer_id and (
                transaction_id is not None and receipt.transaction_id == transaction_id
                or idempotency_key is not None and receipt.idempotency_key == idempotency_key
                or reconciliation_id is not None and receipt.reconciliation_id == reconciliation_id
            ):
                return receipt.outcome()
        raise _unavailable_resource()

    @staticmethod
    def _require_funds(account: Account, quote: ExecutionQuote) -> None:
        if account.available_balance_rial < quote.debit_rial:
            raise _error("INSUFFICIENT_FUNDS", "The available balance cannot cover the total debit.")

    def _transfer_quote(
        self, state: BankingState, context: RequestContext, args: TransferExecutionArguments, *, check_funds: bool,
    ) -> tuple[ExecutionQuote, Posting]:
        rule = self._policy.for_method(args.method)
        self._check_transfer_amount(args.amount_rial, rule.limit_rial)
        actual_type = "card" if args.source_card_id is not None else "account"
        if actual_type != transfer_source_type(args.method):
            raise _error("INCOMPATIBLE_FUNDING_SOURCE", "The funding source type is incompatible with the method.")
        source = self._debit_account(state, context, args)
        recipient = state.recipients.get(args.destination_id)
        if recipient is None or recipient.customer_id != context.customer_id:
            raise _unavailable_resource()
        if not recipient.active:
            raise _error("INVALID_DESTINATION", "The transfer destination is unavailable.")
        if args.destination_reference_id is None:
            matches = [item for item in recipient.destinations() if transfer_destination_compatible(
                args.method, item.destination_type, internal=isinstance(item.settlement, InternalDestination),
            )]
            if not matches and args.method == "INTERNAL_TRANSFER" and isinstance(recipient.destination, ExternalDestination):
                raise _error("UNSUPPORTED_METHOD", "This method requires an internal destination.")
            if len(matches) != 1:
                raise _error("INVALID_DESTINATION", "A unique compatible destination is required.")
            selected = matches[0]
        else:
            selected = next((item for item in recipient.destinations() if item.reference_id == args.destination_reference_id), None)
            if selected is None or selected.binding() != args.destination_binding:
                raise _error("PREPARED_TERMS_CHANGED", "The registered destination binding changed.",
                             ErrorCategory.CONFIRMATION_FAILURE)
        if not transfer_destination_compatible(
            args.method, selected.destination_type, internal=isinstance(selected.settlement, InternalDestination),
        ):
            raise _error("UNSUPPORTED_METHOD", "This method is incompatible with the registered destination.")
        if not self.destination_available(state, selected):
            raise _error("INVALID_DESTINATION", "The registered destination is unavailable.")
        destination = selected.settlement
        if isinstance(destination, InternalDestination):
            target = state.accounts[destination.account_id]
            if target.account_id == source.account_id or target.status != "ACTIVE":
                raise _error("INVALID_DESTINATION", "The transfer destination is unavailable.")
            credit = Posting(kind="ACCOUNT", reference=target.account_id, delta_rial=args.amount_rial)
        else:
            credit = Posting(kind="EXTERNAL_SETTLEMENT", reference=destination.reference, delta_rial=args.amount_rial)
        quote = ExecutionQuote(amount_rial=args.amount_rial, fee_rial=rule.fee_rial)
        if check_funds:
            self._require_funds(source, quote)
        return quote, credit

    @staticmethod
    def _check_transfer_amount(amount_rial: int, limit_rial: int) -> None:
        if type(amount_rial) is not int or amount_rial <= 0:
            raise _error("INVALID_AMOUNT", "The transfer amount must be positive.", ErrorCategory.INVALID_ARGUMENTS)
        if amount_rial > limit_rial:
            raise BankingError(StructuredError(
                category=ErrorCategory.BUSINESS_ERROR, code="TRANSFER_LIMIT",
                message="The amount exceeds the synthetic method limit.", transfer_limit_rial=limit_rial,
            ))

    def validate_transfer_amount(self, context: RequestContext, method: TransferMethod, amount_rial: int) -> None:
        self._read(context)
        self._check_transfer_amount(amount_rial, self._policy.for_method(method).limit_rial)

    def validate_transfer(self, context: RequestContext, arguments: TransferExecutionArguments) -> ExecutionQuote:
        args = _validated_record(arguments, TransferExecutionArguments)
        return self._transfer_quote(self._read(context), context, args, check_funds=True)[0]

    def calculate_transfer_fee(self, context: RequestContext, arguments: TransferExecutionArguments) -> int:
        args = _validated_record(arguments, TransferExecutionArguments)
        return self._transfer_quote(self._read(context), context, args, check_funds=False)[0].fee_rial

    def _installment_quote(
        self, state: BankingState, context: RequestContext, args: InstallmentExecutionArguments,
    ) -> ExecutionQuote:
        source = self._debit_account(state, context, args)
        loan = self._loan(state, context, args.loan_id)
        installment = state.installments.get(args.installment_id)
        if installment is None or installment.loan_id != loan.loan_id:
            raise _unavailable_resource()
        if installment.status == "PAID":
            raise _error("INSTALLMENT_ALREADY_PAID", "This installment has already been paid.")
        if loan.status != "ACTIVE":
            raise _error("LOAN_RESTRICTED", "The loan is unavailable for payment.")
        if args.amount_rial != installment.amount_rial:
            raise _error("INSTALLMENT_AMOUNT_CHANGED", "The amount must match the unpaid installment.",
                         ErrorCategory.CONFIRMATION_FAILURE)
        quote = ExecutionQuote(amount_rial=installment.amount_rial, fee_rial=0)
        self._require_funds(source, quote)
        return quote

    def validate_installment_payment(
        self, context: RequestContext, arguments: InstallmentExecutionArguments,
    ) -> ExecutionQuote:
        return self._installment_quote(self._read(context), context, _validated_record(arguments, InstallmentExecutionArguments))

    def execute_transfer(self, context: RequestContext, authorization: AuthorizedExecution) -> ExecutionOutcome:
        return self._execute(context, authorization, TransferExecutionArguments)

    def pay_installment(self, context: RequestContext, authorization: AuthorizedExecution) -> ExecutionOutcome:
        return self._execute(context, authorization, InstallmentExecutionArguments)

    def _execute(
        self, context: RequestContext, authorization: AuthorizedExecution,
        argument_type: type[TransferExecutionArguments] | type[InstallmentExecutionArguments],
    ) -> ExecutionOutcome:
        if (not isinstance(authorization, AuthorizedExecution)
                or (authorization.customer_id, authorization.session_id) != (context.customer_id, context.session_id)):
            raise _error("AUTHORIZATION_MISMATCH", "A matching trusted execution grant is required.",
                         ErrorCategory.CONFIRMATION_FAILURE)
        authorization = _validated_record(authorization, AuthorizedExecution)
        operation = authorization.operation
        if not isinstance(operation.arguments, argument_type):
            raise _error("AUTHORIZATION_MISMATCH", "The execution grant does not match this operation.",
                         ErrorCategory.CONFIRMATION_FAILURE)
        args = operation.arguments
        key = (context.customer_id, authorization.idempotency_key)
        self._available()
        with self._store.transaction() as state:
            self._check_customer(state, context)
            record = state.idempotency.get(key)
            if record is not None:
                if record.operation != operation:
                    raise _error("IDEMPOTENCY_CONFLICT", "The execution key is bound to another operation.",
                                 ErrorCategory.STATE_CONFLICT)
                return record.outcome
            if any(
                owner == context.customer_id and item.operation.operation_id == operation.operation_id
                for (owner, _), item in state.idempotency.items()
            ) or any(
                isinstance(receipt, Transaction) and receipt.customer_id == context.customer_id and (
                    receipt.idempotency_key == authorization.idempotency_key
                    or receipt.operation.operation_id == operation.operation_id
                ) for receipt in state.transactions.values()
            ):
                raise _error("IDEMPOTENCY_CONFLICT", "The operation or execution key is already bound.",
                             ErrorCategory.STATE_CONFLICT)
            try:
                if isinstance(args, TransferExecutionArguments):
                    if operation.condition is not None:
                        predicate = operation.condition
                        source_id = predicate.source_id
                        if predicate.source_type == "card":
                            source_id = self._card(state, context, source_id).account_id
                        balance = self._account(state, context, source_id).available_balance_rial
                        if not predicate.matches(balance):
                            raise _error("CONDITION_CHANGED", "The transfer balance condition is no longer met.",
                                         ErrorCategory.BUSINESS_ERROR)
                    quote, credit = self._transfer_quote(state, context, args, check_funds=True)
                else:
                    quote = self._installment_quote(state, context, args)
                    credit = Posting(kind="LOAN_CLEARING", reference=args.loan_id, delta_rial=args.amount_rial)
                if quote.fee_rial != operation.fee_rial:
                    raise _error("PREPARED_TERMS_CHANGED", "The prepared fee no longer matches the quoted fee.",
                                 ErrorCategory.CONFIRMATION_FAILURE)
                if self._scenario == Scenario.TRANSACTION_TIMEOUT and self._timeout_phase == TimeoutPhase.BEFORE_COMMIT:
                    raise _error("TIMEOUT_BEFORE_COMMIT", "The operation stopped before any financial effect.",
                                 ErrorCategory.FINANCIAL_EXECUTION_ERROR)
            except BankingError as error:
                outcome = ExecutionOutcome(
                    operation_id=operation.operation_id, status=ExecutionStatus.FAILED,
                    idempotency_key=authorization.idempotency_key, error=error.error,
                )
                state.idempotency[key] = IdempotencyRecord(operation=operation, outcome=outcome)
                return outcome
            number = state.next_transaction_number
            timed_out = self._scenario == Scenario.TRANSACTION_TIMEOUT and self._timeout_phase == TimeoutPhase.AFTER_COMMIT
            postings = (
                Posting(kind="ACCOUNT", reference=args.source_account_id, delta_rial=-quote.debit_rial),
                credit,
            )
            if quote.fee_rial:
                postings += (Posting(kind="FEE_CLEARING", reference="SYN-FEE-CLEARING", delta_rial=quote.fee_rial),)
            receipt = Transaction(
                transaction_id=f"SYN-TXN-{number:06}", customer_id=context.customer_id, operation=operation,
                idempotency_key=authorization.idempotency_key, committed_at=datetime.now(UTC),
                postings=postings, reconciliation_id=f"SYN-RECON-{number:06}" if timed_out else None,
            )
            if receipt.transaction_id in state.transactions:
                raise _error("TRANSACTION_CONFLICT", "The receipt identifier is already in use.", ErrorCategory.STATE_CONFLICT)
            self._apply_postings(state, receipt)
            state.transactions[receipt.transaction_id] = receipt
            state.next_transaction_number += 1
            outcome = receipt.outcome()
            state.idempotency[key] = IdempotencyRecord(operation=operation, outcome=outcome)
        if timed_out:
            return ExecutionOutcome(
                operation_id=operation.operation_id, status=ExecutionStatus.UNKNOWN,
                idempotency_key=authorization.idempotency_key, reconciliation_id=receipt.reconciliation_id,
                error=_error("TIMEOUT_AFTER_COMMIT", "The response timed out. Look up the outcome before taking action.",
                             ErrorCategory.UNKNOWN_FINANCIAL_OUTCOME).error,
            )
        return outcome

    @staticmethod
    def _apply_postings(state: BankingState, receipt: Transaction) -> None:
        for posting in receipt.postings:
            if posting.kind == "ACCOUNT":
                account = state.accounts[posting.reference]
                state.accounts[posting.reference] = account.model_copy(
                    update={"balance_rial": account.balance_rial + posting.delta_rial},
                )
        args = receipt.operation.arguments
        if isinstance(args, InstallmentExecutionArguments):
            installment = state.installments[args.installment_id]
            state.installments[args.installment_id] = installment.model_copy(
                update={"status": "PAID", "payment_transaction_id": receipt.transaction_id},
            )
            loan = state.loans[args.loan_id]
            remaining = loan.remaining_debt_rial - args.amount_rial
            state.loans[args.loan_id] = loan.model_copy(
                update={"remaining_debt_rial": remaining, "status": "ACTIVE" if remaining else "CLOSED"},
            )
