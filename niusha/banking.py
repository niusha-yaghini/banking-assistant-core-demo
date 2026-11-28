"""Authorize and execute the two MCP read tools over synthetic storage."""
import hashlib
import hmac
import json
import os
import subprocess
import time
from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import Field, StrictInt

from .contracts import BankingResult, CardSummary, Contract, Resource, Transaction

MASK = "\u2022" * 4 + " "
DEMO_USER = "00000000-0000-0000-0000-000000000001"
OTHER_USER = "00000000-0000-0000-0000-000000000002"
MULTI_USER = "00000000-0000-0000-0000-000000000003"


class BankingContext(Contract):
    request_id: str
    user_reference: str
    session_id: str
    expires_at: int
    proof: str = ""


def signed(context: BankingContext, secret: bytes) -> BankingContext:
    payload = json.dumps(context.model_dump(exclude={"proof"}), sort_keys=True).encode()
    return context.model_copy(update={"proof": hmac.new(secret, payload, hashlib.sha256).hexdigest()})


class ReadInput(Contract):
    context: BankingContext
    reference: str | None = Field(default=None, max_length=80)
    kind: Literal["account", "card"] | None = None
    hint: str | None = Field(default=None, max_length=80)
    limit: StrictInt = Field(default=5, ge=1, le=20)


@dataclass(frozen=True)
class Owned:
    resource: Resource
    balance_irr: int
    alias: str | None = None
    linked_account: str | None = None


class ReadRepository(Protocol):
    def resources(self, user: str) -> list[Owned]: ...
    def history(self, user: str, ref: str | None, limit: int) -> tuple[Transaction, ...]: ...


class FixtureRepository:
    """In-process synthetic fixture adapter for the local STDIO child."""
    def __init__(self):
        self.owned = {
            DEMO_USER: [Owned(Resource(reference="a-demo", kind="account", display="حساب •••• 1100"),
                              34_000_000, "سپید"),
                        Owned(Resource(reference="c-demo", kind="card", display="کارت •••• 1200"),
                              34_000_000, "کبود", MASK + "1100")],
            OTHER_USER: [Owned(Resource(reference="c-foreign", kind="card", display="کارت •••• 7500"),
                               99_000_000, "نیلی")],
            MULTI_USER: [Owned(Resource(reference="c-multi-a", kind="card", display="کارت •••• 3201"),
                               120_000, "آبی", MASK + "3101"),
                         Owned(Resource(reference="c-multi-b", kind="card", display="کارت •••• 3202"),
                               330_000, "نارنجی", MASK + "3102")],
        }

    def resources(self, user: str) -> list[Owned]:
        return self.owned.get(user, [])

    def history(self, user: str, ref: str | None, limit: int) -> tuple[Transaction, ...]:
        if user == DEMO_USER and ref in (None, "a-demo", "c-demo"):
            return (Transaction(amount_irr=2_500_000, transaction_type="CARD_TO_CARD",
                                timestamp="2026-11-20T10:00:00Z", status="SUCCEEDED",
                                masked_resource="•••• 1200"),)[:limit]
        if user == OTHER_USER and ref in (None, "c-foreign"):
            return (Transaction(amount_irr=99_000_000, transaction_type="CARD_TO_CARD",
                                timestamp="2026-11-20T12:00:00Z", status="FAILED",
                                masked_resource="•••• 7500"),)[:limit]
        return ()


class PostgresRepository:
    """Read the approved tables through the existing PostgreSQL CLI."""
    def __init__(self, command: list[str]):
        self.command = command

    def query(self, sql: str, *, mutation: bool = False, **params: str):
        arguments = [arg for k, v in params.items() for arg in ("-v", f"{k}={v}")]
        result = subprocess.run(
            [*self.command, "-X", "-qAt", "-w", "-v", "ON_ERROR_STOP=1", *arguments, "-f", "-"],
            input=("BEGIN;" if mutation else "BEGIN READ ONLY;") + "\n" + sql + "\nCOMMIT;", capture_output=True,
            encoding="utf-8", timeout=3, check=True)
        return json.loads(result.stdout)

    def resources(self, user: str) -> list[Owned]:
        rows = self.query("""
            SELECT coalesce(json_agg(r ORDER BY kind, reference), '[]'::json) FROM (
              SELECT a.id AS reference, 'account' AS kind, right(a.account_number,4) AS suffix, a.balance_irr, NULL::text AS linked_suffix
              FROM accounts a JOIN users u ON u.id=a.user_id
              WHERE a.user_id=:'owner'::uuid AND a.status='ACTIVE' AND u.status='ACTIVE'
              UNION ALL
              SELECT c.id, 'card', right(c.card_number,4), a.balance_irr, right(a.account_number,4)
              FROM cards c JOIN accounts a ON a.id=c.account_id JOIN users u ON u.id=a.user_id
              WHERE a.user_id=:'owner'::uuid AND a.status='ACTIVE' AND u.status='ACTIVE' AND c.status='ACTIVE'
            ) r;
        """, owner=user)
        return [Owned(Resource(reference=r["reference"], kind=r["kind"],
                               display=("کارت" if r["kind"] == "card" else "حساب") + " •••• " + r["suffix"]),
                      r["balance_irr"], linked_account=(MASK + r["linked_suffix"])
                      if r["linked_suffix"] else None) for r in rows]

    def history(self, user: str, ref: str | None, limit: int) -> tuple[Transaction, ...]:
        rows = self.query("""
            SELECT coalesce(json_agg(r ORDER BY timestamp DESC, id DESC), '[]'::json) FROM (
              SELECT f.id, f.amount_irr, f.method AS transaction_type, f.finalized_at AS timestamp,
                     f.status, concat('•••• ',right(coalesce(c.card_number,a.account_number),4)) AS masked_resource
              FROM financial_operations f
              JOIN users u ON u.id=f.user_id
              JOIN accounts a ON a.id=f.source_account_id AND a.user_id=f.user_id
              LEFT JOIN cards c ON c.id=f.source_card_id AND c.account_id=a.id
              WHERE f.user_id=:'owner'::uuid AND u.status='ACTIVE'
                AND f.status IN ('SUCCEEDED','FAILED','REJECTED','CANCELLED')
                AND f.finalized_at IS NOT NULL
                AND (:'ref'='' OR f.source_account_id::text=:'ref' OR c.id::text=:'ref')
              ORDER BY f.finalized_at DESC, f.id DESC LIMIT :'max_rows'::int
            ) r;
        """, owner=user, ref=ref or "", max_rows=str(limit))
        return tuple(Transaction.model_validate({**{k: v for k, v in row.items() if k != "id"},
                                                  "reference": row["id"]}) for row in rows)


def configured_repository() -> ReadRepository:
    container = os.environ.get("NIUSHA_PG_CONTAINER")
    if container:
        return PostgresRepository(["docker", "exec", "-i", container, "psql", "-U", "postgres", "-d", "niusha_demo"])
    if os.environ.get("NIUSHA_PSQL"):
        return PostgresRepository([os.environ["NIUSHA_PSQL"], "-h", "127.0.0.1", "-d", "niusha_demo"])
    return FixtureRepository()


def run_read(tool: str, request: ReadInput, secret: bytes, repository: ReadRepository) -> BankingResult:
    context = request.context
    if context.expires_at <= int(time.time()) or not hmac.compare_digest(
            context.proof, signed(context, secret).proof):
        return BankingResult(status="INVALID_SESSION")
    if tool not in {"get_recent_transactions", "get_balance", "list_user_cards", "list_user_accounts"}:
        raise ValueError("Unknown read tool")
    resources = repository.resources(context.user_reference)
    if tool == "list_user_accounts":
        return BankingResult(status="OK", options=tuple(r.resource for r in resources if r.resource.kind == "account"))
    if tool == "list_user_cards":
        return BankingResult(status="OK", cards=tuple(
            CardSummary(resource=r.resource, linked_account=r.linked_account, balance_irr=r.balance_irr)
            for r in resources if r.resource.kind == "card"))
    if request.reference:
        resources = [r for r in resources if r.resource.reference == request.reference]
        if not resources or (request.kind and resources[0].resource.kind != request.kind):
            return BankingResult(status="UNAUTHORIZED_RESOURCE")
    elif request.kind:
        resources = [r for r in resources if r.resource.kind == request.kind]
    if request.hint:
        narrowed = [r for r in resources if request.hint in (r.alias, r.resource.display)]
        if len(narrowed) != 1:
            return BankingResult(status="CLARIFY", options=tuple(r.resource for r in resources))
        resources = narrowed
    resolved = None
    if tool == "get_balance" or request.reference or request.kind or request.hint:
        if len(resources) != 1:
            return BankingResult(status="CLARIFY", options=tuple(r.resource for r in resources))
        chosen = resources[0]
        if tool == "get_balance":
            return BankingResult(status="OK", balance_irr=chosen.balance_irr,
                                 resolved_resource=chosen.resource)
        resolved = chosen.resource
        ref = resolved.reference
    else:
        ref = None
    return BankingResult(status="OK", transactions=repository.history(context.user_reference, ref, request.limit),
                         resolved_resource=resolved)
