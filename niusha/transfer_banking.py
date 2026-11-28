"""Synthetic transfer contracts and the authoritative PostgreSQL adapter."""
import hashlib
import hmac
import secrets
import time
from uuid import UUID, uuid4
from typing import Literal

from pydantic import Field, StrictInt

from .banking import BankingContext, PostgresRepository, signed
from .contracts import Contract

TRANSFER_TOOLS = {
    "list_previous_recipients": "list", "resolve_recipient": "resolve",
    "validate_transfer": "prepare",
    "confirm_transfer": "confirm", "verify_mock_otp": "verify",
    "execute_transfer": "execute", "cancel_transfer": "cancel", "get_operation_status": "status",
}


class TransferInput(Contract):
    context: BankingContext
    operation_id: UUID | None = None
    task_id: UUID | None = None
    revision: StrictInt = Field(default=1, ge=1)
    source: UUID | None = None
    destination: UUID | None = None
    amount_irr: StrictInt | None = Field(default=None, gt=0, le=9223372036854775807)
    challenge_id: UUID | None = None
    otp: str | None = Field(default=None, pattern=r"^[0-9]{6}$")
    recipient: str | None = Field(default=None, max_length=100)
    card_number: str | None = Field(default=None, pattern=r"^[0-9]{16}$")
    method: Literal["CARD_TO_CARD", "ACCOUNT_TO_ACCOUNT"] = "CARD_TO_CARD"
    validation_mode: Literal["PREPARE", "CORRECTION_BEGIN"] = "PREPARE"


def eligible_card(number: str) -> bool:
    return len(number) == 16 and number.isascii() and number.isdecimal() and sum(
        int(c) * 2 - (9 if int(c) >= 5 else 0) if i % 2 == 0 else int(c)
        for i, c in enumerate(number)) % 10 == 0


def recipients(repo, owner, recipient=None):
    return repo.query("""
       SELECT coalesce(json_agg(r ORDER BY last_at DESC, reference),'[]'::json) FROM (
         SELECT c.id AS reference,a.id AS account_reference,coalesce(r.display_alias,u.display_name) AS name,
           coalesce(r.normalized_alias,split_part(u.display_name,' ',1)) AS alias,
           coalesce(nullif(to_jsonb(c)->>'cardholder_name',''),u.display_name) AS cardholder_name,
           nullif(to_jsonb(c)->>'bank_name','') AS bank_name,
           concat(repeat(chr(8226),4),' ', right(c.card_number,4)) AS mask,
           count(*) AS transaction_count,max(f.finalized_at) AS last_at,
           max(f.finalized_at) FILTER (WHERE f.status='SUCCEEDED') AS last_success_at,
           (array_agg(f.status ORDER BY f.finalized_at DESC,f.id DESC))[1] AS last_status
         FROM financial_operations f JOIN cards c ON c.id=f.destination_card_id
         JOIN accounts a ON a.id=c.account_id AND a.id=f.destination_account_id
         JOIN users u ON u.id=a.user_id
         LEFT JOIN recipients r ON r.owner_user_id=f.user_id AND r.destination_card_id=c.id
           AND r.destination_account_id=a.id AND r.status='ACTIVE'
         WHERE f.user_id=:'owner'::uuid AND c.status='ACTIVE' AND a.status='ACTIVE' AND u.status='ACTIVE'
           AND f.status IN ('SUCCEEDED','FAILED','REJECTED','CANCELLED') AND f.finalized_at IS NOT NULL
           AND (:'recipient'='' OR :'recipient' IN (c.id::text, coalesce(r.display_alias,u.display_name),
             coalesce(r.normalized_alias,split_part(u.display_name,' ',1)),
             coalesce(nullif(to_jsonb(c)->>'cardholder_name',''),u.display_name)))
         GROUP BY c.id,c.card_number,a.id,r.display_alias,r.normalized_alias,u.display_name
         HAVING bool_or(f.status='SUCCEEDED')
         ORDER BY last_at DESC,c.id LIMIT 100
       ) r;
    """, owner=owner, recipient=recipient or "")


def run_transfer(tool: str, request: TransferInput, secret: bytes, repo) -> dict:
    context = request.context
    if context.expires_at <= int(time.time()) or not hmac.compare_digest(context.proof, signed(context, secret).proof):
        return {"status": "INVALID_SESSION"}
    if not isinstance(repo, PostgresRepository):
        return {"status": "UNAVAILABLE"}
    action = TRANSFER_TOOLS[tool]
    if tool == "validate_transfer" and request.validation_mode == "CORRECTION_BEGIN":
        action = "correct"
    owner = context.user_reference
    if not repo.resources(owner):
        return {"status": "INVALID_SESSION"}
    if action in ("list", "resolve"):
        if request.card_number:
            if not eligible_card(request.card_number):
                return {"status": "INVALID_CARD"}
            rows = repo.query("""
              SELECT coalesce(json_agg(r),'[]'::json) FROM (
                SELECT c.id AS reference,a.id AS account_reference,
                  coalesce(r.display_alias,u.display_name) AS name,
                  coalesce(r.normalized_alias,split_part(u.display_name,' ',1)) AS alias,
                  concat(repeat(chr(8226),4),' ',right(c.card_number,4)) AS mask
                FROM cards c JOIN accounts a ON a.id=c.account_id JOIN users u ON u.id=a.user_id
                LEFT JOIN recipients r ON r.owner_user_id=:'owner'::uuid AND r.destination_card_id=c.id
                  AND r.destination_account_id=a.id AND r.status='ACTIVE' AND EXISTS (
                    SELECT 1 FROM financial_operations f WHERE f.user_id=:'owner'::uuid
                      AND f.destination_card_id=c.id AND f.destination_account_id=a.id
                      AND f.status='SUCCEEDED' AND f.finalized_at IS NOT NULL
                  )
                WHERE c.card_number=:'number' AND c.status='ACTIVE' AND a.status='ACTIVE' AND u.status='ACTIVE'
              ) r;
            """, number=request.card_number, owner=owner)
        else:
            rows = ([] if action == "resolve" and not request.recipient else
                    recipients(repo, owner, request.recipient if action == "resolve" else None))
        return {"status": "OK", "recipients": rows}
    if request.operation_id is None:
        return {"status": "INVALID_OPERATION"}
    challenge = request.challenge_id
    code = request.otp
    if action == "confirm":
        challenge = uuid4()
        code = str(100000 + secrets.randbelow(900000))
    if action == "verify" and (challenge is None or code is None):
        return {"status": "INVALID_CHALLENGE"}
    digest = ""
    if challenge is not None and code is not None:
        binding = f"{owner}:{context.session_id}:{request.operation_id}:{request.revision}:{challenge}:{code}".encode()
        digest = hmac.new(secret, binding, hashlib.sha256).hexdigest()
    payload = repo.query("""
      SELECT niusha_transfer(:'action',:'owner'::uuid,:'session'::uuid,:'operation'::uuid,
        :'revision'::bigint,nullif(:'task','')::uuid,nullif(:'source','')::uuid,nullif(:'destination','')::uuid,
        nullif(:'amount','')::bigint,:'auth'::uuid,nullif(:'challenge','')::uuid,:'digest',:'method');
    """, mutation=True, action=action, owner=owner, session=context.session_id,
        operation=str(request.operation_id), revision=str(request.revision), task=context.request_id if action == "verify" else str(request.task_id or ""),
        source=str(request.source or ""), destination=str(request.destination or ""),
        amount=str(request.amount_irr or ""), auth=str(uuid4()), challenge=str(challenge or ""),
        digest=digest, method=request.method)
    if action == "confirm" and payload["status"] == "CONFIRMED":
        payload["sms_event"] = {"type": "MOCK_OTP_DELIVERED", "challenge_id": str(challenge),
                                "operation_id": payload["operation_id"], "detail_revision": payload["detail_revision"],
                                "code": code}
    return payload
