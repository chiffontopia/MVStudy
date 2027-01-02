"""Guard and meter one explicitly authorized, serial G3 acceptance process."""

import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from threading import Lock
from time import monotonic
from unittest.mock import patch

from mvstudy.domains.assistant import chat_model

try:
    import httpx2 as httpx
except ImportError:
    import httpx


ENDPOINT = "https://api.deepseek.com"
MODEL = "deepseek-flash"
LIMIT = 200_000_000  # 2 CNY in units of 10^-8 CNY
MAX_OUTPUT = 1200
if not issubclass(chat_model.DefaultAsyncHttpxClient, httpx.AsyncClient):
    import httpx


class OutboundRejected(RuntimeError):
    pass


def settings(*, live):
    if live:
        endpoint, key, model = (os.environ.get("ASSISTANT_" + suffix, "")
                                for suffix in ("API_ENDPOINT", "API_KEY", "MODEL"))
        if endpoint.rstrip("/") not in {ENDPOINT, ENDPOINT + "/v1"} or model != MODEL or not key:
            raise OutboundRejected("The authorized environment tuple is not available")
        return endpoint, key, model
    return ENDPOINT, "offline-fixture-only", MODEL


def token_cost(usage, *, peak):
    prompt, completion = usage["prompt_tokens"], usage["completion_tokens"]
    hit = usage.get("prompt_cache_hit_tokens", (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0))
    if type(prompt) is not int or type(completion) is not int or type(hit) is not int or not (0 <= hit <= prompt and completion >= 0):
        raise OutboundRejected("Invalid provider usage")
    return (hit * 2 + (prompt - hit) * 100 + completion * 400) * (2 if peak else 1)


class Budget:
    def __init__(self, path, max_requests, label, *, archive=None):
        self.path = path
        self.max_requests = max_requests
        self.label = label
        self.archive = archive

    def __enter__(self):
        prefix = self.archive.read_text(encoding="utf-8") if self.archive else None
        if self.archive and self.path.exists() and self.path.samefile(self.archive):
            raise OutboundRejected("Use the original private ledger, not the archived copy")
        try:
            self.stream = self.path.open("r+" if self.archive else "a+", encoding="utf-8")
        except FileNotFoundError:
            raise OutboundRejected("Resume the existing authorized ledger") from None
        try:
            self._read_locked(prefix)
        except BaseException:
            self.stream.close()
            raise
        return self

    def __exit__(self, *_):
        self.stream.close()  # Closing the open file releases its process lock.

    def _read_locked(self, prefix):
        self.stream.seek(0)
        try:
            if os.name == "nt":
                from msvcrt import locking, LK_NBLCK
                locking(self.stream.fileno(), LK_NBLCK, 1)
            else:
                from fcntl import flock, LOCK_EX, LOCK_NB
                flock(self.stream.fileno(), LOCK_EX | LOCK_NB)
        except OSError:
            raise OutboundRejected("Ledger already in use") from None
        records = self.stream.read()
        if prefix is not None and (not records.startswith(prefix) or not records.endswith("\n")):
            raise OutboundRejected("Ledger does not contain the archived authorization history")
        self.started = {}
        self.finished = {}
        for line in records.splitlines():
            entry = json.loads(line)
            if entry["authorization"] != self.label:
                raise OutboundRejected("Ledger belongs to another authorization")
            number = entry["request"]
            if entry["phase"] == "start" and number == self.used + 1:
                self.started[number] = entry
            elif entry["phase"] == "finish" and number in self.started and number not in self.finished:
                self.finished[number] = entry
            else:
                raise OutboundRejected("Invalid ledger sequence")

    @property
    def used(self):
        return len(self.started)

    @property
    def peak(self):
        return sum(self.finished.get(i, {}).get("peak_units", entry["reserve_units"])
                   for i, entry in self.started.items())

    def append(self, entry):
        # Save the debit before handing the request to the network, including failures.
        self.stream.seek(0, os.SEEK_END)
        self.stream.write(json.dumps({**entry, "authorization": self.label}, ensure_ascii=False) + "\n")
        self.stream.flush()
        os.fsync(self.stream.fileno())

    def start(self, scope, body, size):
        reserve = (size + 64 * len(body["messages"])) * 200 + body["max_tokens"] * 800
        if self.used >= self.max_requests or self.peak + reserve > LIMIT:
            raise OutboundRejected("Authorized request or cost ceiling reached")
        entry = {"phase": "start", "request": self.used + 1, "scope": scope,
                 "utc": datetime.now(timezone.utc).isoformat(), "model": body["model"],
                 "stream": body.get("stream", False), "roles": [m["role"] for m in body["messages"]],
                 "input_bytes": size, "reserve_units": reserve}
        self.append(entry)
        self.started[entry["request"]] = entry
        return entry["request"]

    def finish(self, request, usage, seconds, status):
        if request not in self.started or request in self.finished:
            raise OutboundRejected("No open debit belongs to this request")
        peak = token_cost(usage, peak=True) if usage else self.started[request]["reserve_units"]
        entry = {"phase": "finish", "request": request, "status": status, "elapsed_ms": round(seconds * 1000),
                 "usage": usage, "peak_units": peak, "off_peak_units": token_cost(usage, peak=False) if usage else None}
        self.append(entry)
        self.finished[request] = entry
        if peak > self.started[request]["reserve_units"] or self.peak > LIMIT:
            raise OutboundRejected("Observed charge estimate exceeds its reserved ceiling")


def check_wire(request, expected_endpoint):
    expected = expected_endpoint.rstrip("/") + "/chat/completions"
    if request.method != "POST" or str(request.url) != expected:
        raise OutboundRejected("Unapproved model endpoint")
    body = json.loads(request.content)
    if (body.keys() - {"messages", "model", "max_tokens", "stream", "stream_options", "thinking", "tool_choice",
                       "response_format"}
            or body.get("model") != MODEL or body.get("thinking") != {"type": "disabled"}
            or type(body.get("max_tokens")) is not int or not 0 < body["max_tokens"] <= MAX_OUTPUT
            or type(body.get("stream", False)) is not bool or not body.get("messages")
            or body.get("tool_choice", "none") != "none"
            or ("response_format" in body and (body.get("stream") or body["response_format"] != {"type": "json_object"}))
            or ("stream_options" in body and body["stream_options"] != {"include_usage": True})):
        raise OutboundRejected("Unapproved model request options or provider-native tools")
    for message in body["messages"]:
        if (not isinstance(message, dict) or message.keys() != {"role", "content"}
                or message["role"] not in {"system", "user", "assistant"} or not isinstance(message["content"], str)):
            raise OutboundRejected("Only authorized text messages may be sent")
        try:
            chat_model.check_teaching_text(message["content"])
        except chat_model.AssistantError:
            raise OutboundRejected("Prohibited content at model egress") from None
    return body


def _usage(value):
    if value is None:
        return None
    fields = value.model_dump(exclude_none=True)
    return {key: fields[key] for key in ("prompt_tokens", "completion_tokens", "prompt_cache_hit_tokens",
                                          "prompt_cache_miss_tokens", "total_tokens", "prompt_tokens_details") if key in fields}


@contextmanager
def guarded_chat(endpoint, budget, scope, approve, *, transport=None, observe_decision=None, observe_answer=None):
    """Patch only the isolated process's G3 client. No trace, proxy, redirect, or retry."""
    if transport is None and budget is None:
        raise OutboundRejected("Live requires a budget; dry mode requires a local transport")
    client, completions = chat_model.DefaultAsyncHttpxClient, chat_model.TerminalChatCompletions
    gate = Lock()
    active_request = None
    status = None
    checked = False

    async def request_hook(request):
        nonlocal active_request, checked
        if checked:
            raise OutboundRejected("Repeated request in serial acceptance run")
        checked = True
        body = check_wire(request, endpoint)
        approve(body)
        if budget is not None:
            active_request = budget.start(scope(), body, len(request.content))

    async def response_hook(response):
        nonlocal status
        status = response.status_code

    def finish(usage, start):
        nonlocal active_request, status, checked
        try:
            if active_request is not None:
                budget.finish(active_request, usage, monotonic() - start, status)
        finally:
            active_request, status, checked = None, None, False
            gate.release()

    def guarded_client(**kwargs):
        if transport is not None:
            kwargs["transport"] = transport
        return client(**kwargs, event_hooks={"request": [request_hook], "response": [response_hook]})

    class MeteredCompletions(completions):
        async def create(self, *, stream=False, **kwargs):
            if not gate.acquire(blocking=False):
                raise OutboundRejected("Concurrent request in serial acceptance run")
            start = monotonic()
            try:
                response = await super().create(stream=stream, **kwargs)
            except BaseException:
                finish(None, start)
                raise
            if not stream:
                try:
                    if observe_decision is not None:
                        observe_decision(response.choices[0].message.content)
                finally:
                    finish(_usage(response.usage), start)
                return response

            async def chunks():
                usage = None
                parts = []
                try:
                    async for chunk in response:
                        usage = _usage(chunk.usage) or usage
                        if observe_answer is not None:
                            parts.extend(c.delta.content for c in chunk.choices if c.index == 0 and c.delta.content)
                        yield chunk
                    if observe_answer is not None:
                        observe_answer("".join(parts))
                finally:
                    try:
                        await response.aclose()
                    finally:
                        finish(usage, start)
            return chunks()

    with patch.object(chat_model, "DefaultAsyncHttpxClient", guarded_client), patch.object(
        chat_model, "TerminalChatCompletions", MeteredCompletions,
    ):
        yield
