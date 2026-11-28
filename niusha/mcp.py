"""Persistent local STDIO MCP client and read-only child entry point."""
import asyncio
import json
import os
import secrets
import subprocess
import sys
from typing import Protocol

from pydantic import ValidationError

from .banking import BankingContext, DEMO_USER, ReadInput, configured_repository, run_read, signed
from .contracts import BankingResult, TaskCandidate

from .transfer_banking import TRANSFER_TOOLS, TransferInput, run_transfer

READ_TOOLS = ("get_recent_transactions", "get_balance", "list_user_cards", "list_user_accounts")
TOOLS = (*READ_TOOLS, *TRANSFER_TOOLS)
VERSION = "2024-11-05"


class BankingExecutor(Protocol):
    async def execute(self, context: BankingContext, task: TaskCandidate,
                      reference: str | None = None) -> BankingResult: ...


class McpBanking:
    def __init__(self):
        self.secret = secrets.token_bytes(32)
        self.process = None
        self.lock = asyncio.Lock()
        self.recovery_lock = asyncio.Lock()
        self.sequence = 0

    async def start(self) -> None:
        self.process = await asyncio.create_subprocess_exec(
            sys.executable, "-B", "-m", "niusha.mcp", stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            env={**os.environ, "NIUSHA_CHILD_PROOF_KEY": self.secret.hex(), "PYTHONIOENCODING": "utf-8"})
        try:
            reply = await self.rpc("initialize", {"protocolVersion": VERSION,
                                                   "capabilities": {}, "clientInfo": {"name": "niusha", "version": "0.1"}})
            if reply["protocolVersion"] != VERSION:
                raise ValueError("Unsupported MCP revision")
            await self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
            inventory = await self.rpc("tools/list", {})
            if {tool["name"] for tool in inventory["tools"]} != set(TOOLS):
                raise ValueError("Unexpected MCP tool inventory")
        except BaseException:
            await self.close()
            raise

    async def send(self, message: dict) -> None:
        if self.process is None or self.process.stdin is None:
            raise ConnectionError("MCP child unavailable")
        self.process.stdin.write((json.dumps(message) + "\n").encode())
        await self.process.stdin.drain()

    async def rpc(self, method: str, params: dict) -> dict:
        async with self.lock:
            if self.process is None or self.process.stdout is None:
                raise ConnectionError("MCP child unavailable")
            self.sequence += 1
            request_id = self.sequence
            try:
                await asyncio.wait_for(self.send({"jsonrpc": "2.0", "id": request_id,
                                                  "method": method, "params": params}), 5)
                line = await asyncio.wait_for(self.process.stdout.readline(), 5)
                message = json.loads(line)
                if message.get("id") != request_id or message.get("jsonrpc") != "2.0":
                    raise ValueError("Invalid MCP response envelope")
                if "error" in message:
                    raise ValueError("MCP tool error")
                return message["result"]
            except BaseException:
                await self.close()
                raise

    async def execute(self, context: BankingContext, task: TaskCandidate,
                      reference: str | None = None) -> BankingResult:
        if task.expected_operation not in READ_TOOLS:
            return BankingResult(status="UNAVAILABLE")
        if reference is None and task.resource_ordinal is not None:
            if task.resource_kind not in {"card", "account"}:
                return BankingResult(status="UNAVAILABLE")
            is_card = task.resource_kind == "card"
            owned = await self.read("list_user_cards" if is_card else "list_user_accounts",
                                    ReadInput(context=context))
            if owned.status != "OK":
                return owned
            options = tuple(card.resource for card in owned.cards) if is_card else owned.options
            if task.resource_ordinal > len(options):
                return BankingResult(status="CLARIFY", options=options) if options else BankingResult(
                    status="UNAUTHORIZED_RESOURCE")
            reference = options[task.resource_ordinal - 1].reference
        data = ReadInput(context=context, reference=reference, kind=task.resource_kind,
                         hint=None if reference else task.resource_hint,
                         limit=1 if task.expected_operation == "get_recent_transactions" else 5)
        return await self.read(task.expected_operation, data)

    async def read(self, tool: str, data: ReadInput) -> BankingResult:
        if tool not in READ_TOOLS:
            return BankingResult(status="UNAVAILABLE")
        wire = data.model_copy(update={"context": signed(data.context, self.secret)})
        try:
            reply = await self.rpc("tools/call", {"name": tool, "arguments": wire.model_dump()})
            if reply.get("isError"):
                return BankingResult(status="UNAVAILABLE")
            result = BankingResult.model_validate_json(reply["content"][0]["text"])
            if result.status == "OK" and tool == "get_balance" and result.balance_irr is None:
                return BankingResult(status="UNAVAILABLE")
            return result
        except (asyncio.TimeoutError, OSError, ValueError, KeyError, IndexError):
            return BankingResult(status="UNAVAILABLE")

    async def transfer(self, tool: str, data: TransferInput) -> dict:
        if tool not in TRANSFER_TOOLS:
            return {"status": "UNAVAILABLE"}
        wire = data.model_copy(update={"context": signed(data.context, self.secret)})
        try:
            if tool == "get_operation_status":
                async with self.recovery_lock:
                    if self.process is None or self.process.returncode is not None:
                        await self.start()
            reply = await self.rpc("tools/call", {"name": tool, "arguments": wire.model_dump(mode="json")})
            if reply.get("isError"):
                return {"status": "UNCERTAIN"}
            return json.loads(reply["content"][0]["text"])
        except (asyncio.TimeoutError, OSError, ValueError, KeyError, IndexError):
            return {"status": "UNCERTAIN"}

    async def close(self) -> None:
        process, self.process = self.process, None
        if process is not None and process.returncode is None:
            try:
                process.terminate()
            except ProcessLookupError:
                pass
            await process.wait()


def serve() -> None:
    secret = bytes.fromhex(os.environ.pop("NIUSHA_CHILD_PROOF_KEY"))
    repository = configured_repository()
    if not repository.resources(DEMO_USER):
        raise RuntimeError("Required synthetic fixture is unavailable")
    initialized = False
    for line in sys.stdin:
        message, ident = None, None
        try:
            message = json.loads(line)
            method, ident = message["method"], message.get("id")
            if method == "notifications/initialized":
                initialized = True
                continue
            if ident is None:
                continue
            if method == "initialize":
                result = {"protocolVersion": VERSION, "capabilities": {"tools": {}},
                          "serverInfo": {"name": "niusha-mock", "version": "0.1"}}
            elif initialized and method == "tools/list":
                result = {"tools": [{"name": name, "inputSchema": (TransferInput if name in TRANSFER_TOOLS else ReadInput).model_json_schema()} for name in TOOLS]}
            elif initialized and method == "tools/call":
                params = message["params"]
                if params["name"] in TRANSFER_TOOLS:
                    wire = run_transfer(params["name"], TransferInput.model_validate(params["arguments"]), secret, repository)
                    content = json.dumps(wire)
                else:
                    wire = run_read(params["name"], ReadInput.model_validate(params["arguments"]), secret, repository)
                    content = wire.model_dump_json()
                result = {"content": [{"type": "text", "text": content}]}
            else:
                print(json.dumps({"jsonrpc": "2.0", "id": ident,
                                  "error": {"code": -32601, "message": "Unknown method"}}), flush=True)
                continue
            print(json.dumps({"jsonrpc": "2.0", "id": ident, "result": result}), flush=True)
        except (ValueError, KeyError, ValidationError):
            print(json.dumps({"jsonrpc": "2.0", "id": message.get("id") if isinstance(message, dict) else None,
                              "error": {"code": -32602, "message": "Invalid request"}}), flush=True)
        except (OSError, subprocess.SubprocessError):
            print(json.dumps({"jsonrpc": "2.0", "id": ident,
                              "result": {"content": [], "isError": True}}), flush=True)


if __name__ == "__main__":
    serve()
