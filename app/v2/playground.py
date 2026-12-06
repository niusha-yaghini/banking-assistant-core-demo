"""Isolated loopback-only V2 Playground application boundary."""

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from functools import partial
from ipaddress import ip_address
from re import compile as compile_pattern, escape
from secrets import token_urlsafe
from threading import Lock
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import Field

from .banking_fixtures import PRIMARY_CUSTOMER, Scenario, make_bank_seed
from .banking_simulator import BankingSimulator
from .banking_store import BankingDataStore
from .context import CONFIRMATION_PHRASE_PREFIX, InputProfile, project_tool_catalog
from .destination_collection import contains_private_destination_number
from .diagnostic_export import ExportPrivacy, export_attempt
from .persian_text import load_persian_text
from .contracts import AgentRequest, Contract, Identifier, RequestContext, Text
from .intelligence import ProviderError
from .ollama_provider import OllamaConfig, OllamaProvider
from .playground_evidence import (
    BoundInteraction, Interaction, current_interaction, fingerprint, projected_interaction,
    record_playground_evidence, scoped_banking_span, validate_playground_evidence, verifies_approval,
    stage_playground_arguments, validate_playground_preparation,
)
from .runtime import build_runtime
from .trusted_selection import choice_is_current
from .state import TaskStatus, TransferTaskData
from .system_prompt import PROMPT_VERSION

_COOKIE = "niusha_v2"
_IN_FLIGHT = {TaskStatus.EXECUTING, TaskStatus.RECONCILIATION_REQUIRED}
_PRIVATE_FIELDS = {"idempotency_key", "approval_reference", "reconciliation_id"}
_TRACE_PRIVATE_FIELDS = _PRIVATE_FIELDS | {"confirmation_id", "reply_to_confirmation_id"}
_CONFIRMATION_CODE = compile_pattern(escape(CONFIRMATION_PHRASE_PREFIX) + "[a-p]{32}")


# Deliberately bounded, whole-message approval policy for the synthetic Playground.
# No substring matching, no model-only approval, no conditional or quoted approvals.
_TYPED_APPROVALS = frozenset({
    "تایید میکنم", "تایید می کنم", "تایید", "تایید عملیات",
    "بله", "آره", "اره", "بلی", "حتما", "باشه", "اوکی",
    "انجام بده", "انجامش بده", "بله انجام بده", "بله انجامش بده",
    "آره انجام بده", "اره انجام بده", "باشه انجام بده", "اوکی انجام بده",
    "بزن", "آره بزن", "اره بزن", "بله بزن", "انتقال بده",
    "اوکی انتقال بده", "بله انتقال بده", "باشه انتقال بده",
    "پرداخت کن", "بله پرداخت کن", "باشه پرداخت کن",
    "بله تایید میکنم", "بله تایید می کنم", "بله تایید",
    "موافقم", "بله موافقم", "تاییدش میکنم", "تاییدش می کنم",
    "آره اوکیه", "اره اوکیه", "آره اوکی", "اره اوکی", "اوکیه",
    "بله اوکیه", "بله اوکی", "باشه اوکیه", "آره تایید میکنم",
    "اره تایید میکنم", "آره تایید می کنم", "اره تایید می کنم",
    "انجامش بده لطفا", "لطفا انجام بده", "لطفا انجامش بده",
    "تایید میکنم انجام بده", "تایید می کنم انجام بده",
    "بله بفرست", "آره بفرست", "اره بفرست", "بفرست",
    "آره انتقال بده", "اره انتقال بده", "آره پرداخت کن", "اره پرداخت کن",
})


def _is_typed_approval(message):
    normalized = message.translate(str.maketrans({
        "ي": "ی", "ى": "ی", "ك": "ک", "أ": "ا", "‌": " ", "،": " ", ",": " ",
    }))
    normalized = " ".join(normalized.split())
    # Only sentence-ending full stops and exclamation marks are allowed.
    # A question mark, quotation or any extra text must not match.
    return normalized.rstrip(".!！").rstrip() in _TYPED_APPROVALS


class MessageSubmission(Contract):
    request_id: UUID = Field(strict=False)
    message: Text = Field(max_length=4000)
    action: Identifier | None = None


class ReconciliationSubmission(Contract):
    task_id: Identifier


@dataclass
class _BrowserSession:
    session_id: str = field(default_factory=lambda: uuid4().hex)
    lock: Lock = field(default_factory=Lock)
    presentations: dict[str, Interaction] = field(default_factory=dict)
    submitted: dict[str, tuple[MessageSubmission, dict]] = field(default_factory=dict)
    active: bool = True

    def scope(self, request_id=None, interaction=None):
        return RequestContext(
            request_id=request_id or str(uuid4()), customer_id=PRIMARY_CUSTOMER, session_id=self.session_id,
            reply_to_message_id=interaction.message_id if interaction and interaction.field == "confirm" else None,
            reply_to_confirmation_id=interaction.value if interaction and interaction.field == "confirm" else None,
        )


def _public(value, *, trace=False):
    if isinstance(value, dict):
        private_fields = _TRACE_PRIVATE_FIELDS if trace else _PRIVATE_FIELDS
        return {key: _public(item, trace=trace) for key, item in value.items() if key not in private_fields}
    if isinstance(value, list):
        return [_public(item, trace=trace) for item in value]
    if trace and isinstance(value, str):
        return _CONFIRMATION_CODE.sub(CONFIRMATION_PHRASE_PREFIX + "[redacted]", value)
    return value


def _recorded_transport(record, capture_enabled):
    bodies = {}
    for direction in ("request", "response"):
        raw = getattr(record, f"raw_{direction}_body")
        status = record.stages.get(f"transport_{direction}")
        if raw is None:
            if status == "withheld":
                status = ("nonlocal_response" if record.error and record.error.code == "OLLAMA_REMOTE_MODEL"
                          else "oversized")
            if status is None:
                status = ("no_inference" if "reconciliation" in record.stages else
                          "provider_body_unavailable" if capture_enabled else "disabled")
            bodies[direction] = {"status": status, "text": None,
                                 "error": record.error.code if record.error else None}
            continue
        try:
            bodies[direction] = {"status": "exact", "text": raw.decode("utf-8")}
        except UnicodeDecodeError:
            bodies[direction] = {"status": "non_utf8", "text": None}
    return bodies


class Playground:
    def __init__(self, provider, *, scenario=Scenario.NORMAL, input_profile: InputProfile = InputProfile.COMPACT):
        self.provider = provider
        self.banking = BankingDataStore(make_bank_seed(scenario))
        self.bank = BankingSimulator(self.banking, scenario=scenario)
        source_span = partial(scoped_banking_span, bank=self.bank, persian=load_persian_text())
        self.runtime = build_runtime(
            provider, self.bank, model=provider.config.model, input_profile=input_profile, verify_approval=verifies_approval,
            validate_semantics=partial(validate_playground_evidence, source_span=source_span),
            record_evidence=partial(record_playground_evidence, source_span=source_span),
            interaction_context=projected_interaction,
            stage_arguments=partial(stage_playground_arguments, source_span=source_span, bank=self.bank),
            validate_preparation=validate_playground_preparation,
        )
        self.lock = Lock()
        self.readiness_lock = Lock()
        self.sessions: dict[str, _BrowserSession] = {}
        self.readiness = {"status": "configured"}

    def readiness_status(self):
        with self.readiness_lock:
            return dict(self.readiness)

    def discover(self, refresh=False):
        with self.readiness_lock:
            if self.readiness["status"] != "configured" and not refresh:
                return dict(self.readiness)
            try:
                advertisement = self.provider.discover_capabilities(refresh=refresh)
            except ProviderError as failure:
                statuses = {"OLLAMA_MODEL_UNAVAILABLE": "model_unavailable",
                            "OLLAMA_REMOTE_MODEL": "native_tools_unsupported"}
                self.readiness = {"status": statuses.get(failure.error.code, "provider_unavailable"),
                                  "error": failure.error.model_dump(mode="json")}
            else:
                status = {True: "advertised_ready", False: "native_tools_unsupported",
                          None: "capability_unknown"}[advertisement.native_tools]
                self.readiness = {"status": status, "advertisement": advertisement.model_dump(mode="json")}
            return dict(self.readiness)

    def provision(self, response):
        token = token_urlsafe(32)
        session = _BrowserSession()
        self.runtime.stores.create(session.scope())
        with self.lock:
            self.sessions[token] = session
        response.set_cookie(_COOKIE, token, httponly=True, samesite="strict", path="/api/v2")
        return session

    def lookup(self, request):
        with self.lock:
            return self.sessions.get(request.cookies.get(_COOKIE, ""))

    def snapshot(self, session):
        scope = session.scope()
        state = self.runtime.stores.load(scope)
        chat, _ = self.runtime.stores.history(scope)
        return {
            "architecture": "V2", "session_id": scope.session_id,
            "state": _public(state.model_dump(mode="json")),
            "chat": [record.model_dump(mode="json") for record in chat],
            "latest_committed_request_id": chat[-1].request_id if chat else None,
            "actions": self.actions(session, state),
        }

    def banking_view(self, scope):
        state = self.banking.snapshot()
        owner = scope.customer_id
        accounts = [item for item in state.accounts.values() if item.customer_id == owner]
        account_ids = {item.account_id for item in accounts}
        loans = [item for item in state.loans.values() if item.customer_id == owner]
        loan_ids = {item.loan_id for item in loans}
        recipients = [{"recipient_id": item.recipient_id, "name": item.name,
                       "destination_type": item.destination.kind, "active": item.active,
                       "registered_destinations": [
                           {"type": target.destination_type, "settlement": target.settlement.kind,
                            "available": item.active and self.bank.destination_available(state, target)}
                           for target in item.destinations()
                       ]}
                      for item in state.recipients.values() if item.customer_id == owner]
        transactions = []
        for item in state.transactions.values():
            if item.customer_id != owner:
                continue
            record = item.model_dump(mode="json", exclude={"postings"})
            record["postings"] = [
                posting.model_dump(mode="json", exclude={"reference"} if posting.reference not in account_ids else set())
                for posting in item.postings
            ]
            transactions.append(record)
        return _public({
            "customer": state.customers[owner].model_dump(mode="json"),
            "accounts": [item.model_dump(mode="json", exclude={"balance_reference_aliases"}) for item in accounts],
            "cards": [item.model_dump(mode="json") for item in state.cards.values() if item.account_id in account_ids],
            "recipients": recipients,
            "loans": [item.model_dump(mode="json") for item in loans],
            "installments": [item.model_dump(mode="json") for item in state.installments.values() if item.loan_id in loan_ids],
            "transactions": transactions,
            "execution_status": [record.outcome.model_dump(mode="json")
                                 for (customer, _), record in state.idempotency.items() if customer == owner],
        })

    @staticmethod
    def is_current(item, state):
        task = next((task for task in state.tasks if task.task_id == item.task_id), None)
        if task is None or task.revision != item.revision:
            return False
        if item.field == "confirm":
            binding = task.confirmation
            return bool(
                binding and task.status == TaskStatus.AWAITING_CONFIRMATION and binding.consumed_at is None
                and binding.presented_at <= datetime.now(UTC) < binding.expires_at
                and binding.assistant_message_id == item.message_id and binding.confirmation_id == item.value
                and item.fingerprint == fingerprint(binding.prepared_operation)
            )
        return choice_is_current(item, task)

    def actions(self, session, state):
        return [{"action": item.token, "task_id": item.task_id, "task_revision": item.revision,
                 "assistant_message_id": item.message_id, "field": item.field, "text": item.label}
                for item in session.presentations.values() if self.is_current(item, state)]

    def add_presentations(self, session, answer, state):
        if answer.assistant_message_id is None:
            return
        tasks = {item.task_id: item for item in state.tasks}
        session.presentations = {key: item for key, item in session.presentations.items() if self.is_current(item, state)}
        for reference in answer.confirmations:
            task = tasks[reference.task_id]
            binding = task.confirmation
            if binding and binding.assistant_message_id == answer.assistant_message_id:
                token = token_urlsafe(24)
                public_code = binding.confirmation_id.translate(str.maketrans("0123456789", "ghijklmnop"))
                phrase = CONFIRMATION_PHRASE_PREFIX + public_code
                session.presentations[token] = Interaction(token, task.task_id, task.revision,
                                                           binding.assistant_message_id, "confirm", phrase,
                                                           binding.confirmation_id, fingerprint(binding.prepared_operation))
        for option in answer.options:
            task = tasks.get(option.task_id)
            if task is None:
                continue
            fields = [pending.field for pending in task.pending_inputs if any(
                (item.label, item.value) == (option.label, option.value) for item in pending.options
            )]
            if len(fields) == 1:
                token = token_urlsafe(24)
                session.presentations[token] = Interaction(token, task.task_id, task.revision,
                                                           answer.assistant_message_id, fields[0], option.label, option.value)

    def submit(self, session, payload):
        request_id = str(payload.request_id)
        old = session.submitted.get(request_id)
        if old:
            if payload != old[0]:
                raise HTTPException(409, detail="REQUEST_ID_REUSE")
            return {"response": old[1], **self.snapshot(session)}
        # Stale browser actions fail before inference; the supplied handle alone never approves a write.
        state = self.runtime.stores.load(session.scope())
        collecting_destination = any(
            isinstance(task.data, TransferTaskData) and task.data.destination_collection is not None
            and task.status == TaskStatus.COLLECTING_INFORMATION
            and any(item.field == "recipient" for item in task.pending_inputs)
            for task in state.tasks
        )
        if contains_private_destination_number(payload.message, require_label=not collecting_destination):
            raise HTTPException(422, detail="SENSITIVE_INPUT")
        if payload.action is not None:
            item = session.presentations.get(payload.action)
            if item is None or item.label != payload.message or not self.is_current(item, state):
                raise HTTPException(409, detail="STALE_INTERACTION")
        else:
            item = next((value for value in session.presentations.values()
                         if value.field == "confirm" and value.label == payload.message), None)
            if (item is not None and not self.is_current(item, state)) or (
                item is None and payload.message.startswith(CONFIRMATION_PHRASE_PREFIX)
            ):
                raise HTTPException(409, detail="STALE_INTERACTION")
            if item is None and _is_typed_approval(payload.message):
                # A typed affirmation binds only to a unique, current confirmation
                # that was the last assistant message actually published to chat.
                candidates = [value for value in session.presentations.values()
                              if value.field == "confirm" and self.is_current(value, state)]
                chat, history = self.runtime.stores.history(session.scope())
                candidate = candidates[0] if len(candidates) == 1 else None
                # A rejected confirmation may leave a reminder as the last chat
                # message. Only a recorded confirmation rejection for this same
                # task and request can extend the original presentation context.
                last = chat[-1] if chat and chat[-1].role == "assistant" else None
                reminder = bool(candidate and last and last.content in {
                    "برای تأیید از گزینه یا عبارت دقیق کنار همین خلاصه استفاده کنید.",
                    "تأیید معتبر برای همین خلاصه لازم است.",
                } and any(
                    record.request_id == last.request_id
                    and record.task_id == candidate.task_id
                    and record.proposed_call.name == "confirm_task"
                    and record.error is not None
                    and record.error.code == "CONFIRMATION_REQUIRED"
                    for record in history
                ))
                if candidate and last and (last.message_id == candidate.message_id or reminder):
                    # Request-local evidence: retain every original binding field.
                    # Never mutate the server-issued presentation or its action token.
                    item = replace(candidate, label=payload.message)
        context = session.scope(request_id, item)
        marker = current_interaction.set(
            BoundInteraction(session.session_id, request_id, item, structured=payload.action is not None) if item else None
        )
        try:
            answer = self.runtime.process(AgentRequest(context=context, message=payload.message), context)
        finally:
            current_interaction.reset(marker)
        self.add_presentations(session, answer, self.runtime.stores.load(context))
        result = answer.model_dump(mode="json")
        session.submitted[request_id] = (payload, result)
        return {"response": result, **self.snapshot(session)}


def _loopback(value):
    try:
        return value == "localhost" or ip_address(value).is_loopback
    except ValueError:
        return False


def _allow_local(request):
    server = request.scope.get("server")
    origin = request.headers.get("origin")
    return (request.client is not None and _loopback(request.client.host) and server is not None
            and _loopback(server[0]) and _loopback(request.url.hostname)
            and not any(name == "forwarded" or name.startswith("x-forwarded-") for name in request.headers)
            and request.headers.get("sec-fetch-site") != "cross-site"
            and (origin is None or origin == f"{request.url.scheme}://{request.url.netloc}"))


def install_routes(app: FastAPI, get_playground, static, *, local_development, sensitive, configuration_error):
    def no_store(response: Response):
        response.headers["Cache-Control"] = "no-store"

    router = APIRouter(dependencies=[Depends(no_store)])

    def local(request):
        if not local_development or not _allow_local(request):
            raise HTTPException(404)

    def playground(request):
        local(request)
        active = get_playground()
        if active is None:
            raise HTTPException(503, detail=f"V2_{(configuration_error() or 'disabled').upper()}")
        return active

    def session_for(active, request):
        session = active.lookup(request)
        if session is None:
            raise HTTPException(404, detail="V2_SESSION_UNAVAILABLE")
        return session

    def check_session(session):
        if not session.active:
            raise HTTPException(404, detail="V2_SESSION_UNAVAILABLE")

    @router.get("/v2", include_in_schema=False)
    def page(request: Request):
        local(request)
        return FileResponse(static / "v2.html", headers={"Cache-Control": "no-store"})

    @router.get("/api/v2/readiness")
    def readiness(request: Request):
        local(request)
        active = get_playground()
        return active.readiness_status() if active else {
            "status": configuration_error() or "disabled",
        }

    @router.post("/api/v2/readiness")
    def discover(request: Request, refresh: bool = False):
        return playground(request).discover(refresh=refresh)

    @router.post("/api/v2/session")
    def initialize(request: Request, response: Response):
        active = playground(request)
        session = active.lookup(request) or active.provision(response)
        with session.lock:
            check_session(session)
            return active.snapshot(session)

    @router.get("/api/v2/session")
    def snapshot(request: Request):
        active = playground(request)
        session = session_for(active, request)
        with session.lock:
            check_session(session)
            return active.snapshot(session)

    @router.post("/api/v2/messages")
    def message(request: Request, payload: MessageSubmission):
        active = playground(request)
        session = session_for(active, request)
        if sensitive(payload.message):
            raise HTTPException(422, detail="SENSITIVE_INPUT")
        if active.readiness_status()["status"] != "advertised_ready":
            raise HTTPException(503, detail="V2_NOT_READY")
        with session.lock:
            check_session(session)
            return active.submit(session, payload)

    @router.get("/api/v2/trace")
    def trace(request: Request, request_id: UUID | None = None):
        active = playground(request)
        session = session_for(active, request)
        with session.lock:
            check_session(session)
            scope = session.scope(str(request_id) if request_id else None)
            record = active.runtime.stores.trace(scope) if request_id else active.runtime.stores.latest_trace(scope)
            if record is None:
                if request_id:
                    raise HTTPException(404, detail="TRACE_UNAVAILABLE")
                return {"trace": None}
            stored_history = [item.model_dump(mode="json") for item in active.runtime.stores.tool_history.list(scope)]
            trace_data = _public(record.model_dump(mode="json", exclude={"raw_request_body", "raw_response_body"}),
                                 trace=True)
            bodies = _recorded_transport(record, active.provider.config.capture_synthetic_transport)
            return {"trace": trace_data, "transport": bodies, "stored_tools_history": _public(stored_history, trace=True)}

    @router.get("/api/v2/diagnostic-export")
    def diagnostic_export(request: Request, request_id: UUID | None = None):
        active = playground(request)
        session = session_for(active, request)
        with session.lock:
            check_session(session)
            scope = session.scope(str(request_id) if request_id else None)
            stores = active.runtime.stores
            if request_id:
                record = stores.trace(scope)
                if record is None:
                    raise HTTPException(404, detail="TRACE_UNAVAILABLE")
                records, missing = (record,), None
            else:
                records, missing = stores.retained_traces(scope)
            config = active.provider.config
            private_values = {request.cookies.get(_COOKIE)}
            private_values.update(item.token for item in session.presentations.values())
            private_values.update(item.value for item in session.presentations.values() if item.field == "confirm")
            private_values.update(payload.action for payload, _ in session.submitted.values())
            privacy = ExportPrivacy(sensitive, private_values)
            traces = [item.model_dump(mode="json", exclude={"raw_request_body", "raw_response_body"}) for item in records]
            privacy.register_correlations(traces)
            attempts = []
            for item, trace_data in zip(records, traces, strict=True):
                raw = _recorded_transport(item, config.capture_synthetic_transport)
                transport = {direction: privacy.transport(body) for direction, body in raw.items()}
                submitted = session.submitted.get(item.request_id)
                attempt = export_attempt(item, trace_data, {}, submitted=submitted[0] if submitted else None)
                attempts.append({**privacy.scrub(attempt), "transport": transport})
            document = {
                "schema_version": 1, "architecture": "V2", "application_version": app.version,
                "exported_at": datetime.now(UTC).isoformat(), "session_id": scope.session_id,
                "current_configuration": privacy.scrub({
                    "provider": "ollama", "input_profile": active.runtime.input_profile.value,
                    "prompt_version": PROMPT_VERSION,
                    "settings": config.model_dump(mode="json", exclude={"num_thread", "num_gpu"} if config.is_trusted_remote else None),
                }),
            }
            if request_id:
                document.update(scope="current_attempt", attempt=attempts[0])
            else:
                chat, tools = stores.history(scope)
                banking = active.banking_view(scope)
                document.update(
                    scope="full_session", attempts=attempts,
                    conversation=privacy.scrub([item.model_dump(mode="json") for item in chat]),
                    stored_tools_history=privacy.scrub([item.model_dump(mode="json") for item in tools]),
                    current_session_state=privacy.scrub(stores.load(scope).model_dump(mode="json")),
                    current_banking_snapshot=privacy.scrub(banking),
                    retention={"retained_attempts": len(attempts), "known_missing_attempts": missing,
                               "incomplete_attempt_history": bool(missing),
                               "expired_transport_bodies": sum(
                                   body["status"] == "expired" for attempt in attempts
                                   for body in attempt["transport"].values()
                               )},
                )
                document["retention"]["incomplete_transport_history"] = bool(
                    document["retention"]["expired_transport_bodies"]
                )
            document["privacy"] = {"structured_redactions": privacy.redactions,
                                   "raw_policy": "exact only when capture and export privacy checks allow it"}
            return document

    @router.get("/api/v2/configuration")
    def configuration(request: Request):
        active = playground(request)
        session = session_for(active, request)
        with session.lock:
            check_session(session)
            config = active.provider.config
            profile = active.runtime.input_profile
            return {"architecture": "V2", "provider": "ollama", "prompt_version": PROMPT_VERSION,
                    "settings": config.model_dump(mode="json", exclude={"num_thread", "num_gpu"} if config.is_trusted_remote else None),
                    "connection_mode": "trusted_remote" if config.is_trusted_remote else "local",
                    "input_profile": profile.value, "active_model_inputs": profile.active_inputs,
                    "transmits_tools_history": profile.transmits_history, "compact_tool_schemas": profile is InputProfile.COMPACT,
                    "readiness": active.readiness_status(),
                    "locally_verified": False,
                    "tools": [item.model_dump(mode="json") for item in
                              project_tool_catalog(active.runtime.registry.definitions(), profile)]}

    @router.get("/api/v2/banking")
    def banking(request: Request):
        active = playground(request)
        session = session_for(active, request)
        with session.lock:
            check_session(session)
            return active.banking_view(session.scope())

    @router.post("/api/v2/reset")
    def reset(request: Request, response: Response):
        active = playground(request)
        session = session_for(active, request)
        with session.lock:
            check_session(session)
            state = active.runtime.stores.load(session.scope())
            if any(task.status in _IN_FLIGHT for task in state.tasks):
                raise HTTPException(409, detail="RECONCILIATION_REQUIRED")
            session.active = False
            with active.lock:
                active.sessions.pop(request.cookies[_COOKIE], None)
            active.runtime.stores.discard(session.scope())
            return active.snapshot(active.provision(response))

    @router.post("/api/v2/reconcile")
    def reconcile(request: Request, payload: ReconciliationSubmission):
        active = playground(request)
        session = session_for(active, request)
        with session.lock:
            check_session(session)
            outcome = active.runtime.reconcile(session.scope(), payload.task_id)
            if outcome is None:
                raise HTTPException(409, detail="OUTCOME_UNAVAILABLE")
            return {"outcome": _public(outcome.model_dump(mode="json")), **active.snapshot(session)}

    app.include_router(router)
