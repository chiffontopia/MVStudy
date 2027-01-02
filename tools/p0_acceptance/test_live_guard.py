"""Purely local guards; this module cannot make a model request."""

import json
import asyncio
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from live_guard import Budget, ENDPOINT, MODEL, OutboundRejected, check_wire, guarded_chat, httpx as http, token_cost
from mvstudy.domains.assistant import chat_model


def payload():
    return {"model": MODEL, "thinking": {"type": "disabled"}, "max_tokens": 550,
            "messages": [{"role": "user", "content": "为什么边缘会断开？"}]}


def request(*, url=ENDPOINT + "/chat/completions", **change):
    return SimpleNamespace(url=url, method="POST", content=json.dumps({**payload(), **change}).encode())


def test_approved_only_text_and_no_provider_tools():
    assert check_wire(request(), ENDPOINT) == payload()
    assert check_wire(request(response_format={"type": "json_object"}), ENDPOINT)["response_format"]["type"] == "json_object"
    for invalid in (
        request(url="https://model.invalid/chat/completions"),
        request(url=ENDPOINT + "/chat/completions?debug=1"),
        request(tools=[{"type": "web_search"}]),
        request(stream=True, response_format={"type": "json_object"}),
        request(response_format={"type": "json_schema", "json_schema": {"name": "private"}}),
        request(messages=[{"role": "user", "content": [{"type": "image_url"}]}]),
        request(messages=[{"role": "user", "content": "账号:123456"}]),
        request(messages=[{"role": "user", "content": "file_id:private-object"}]),
        request(model="different-model"),
        request(max_tokens=1201),
    ):
        with pytest.raises(OutboundRejected):
            check_wire(invalid, ENDPOINT)


def test_budget_counts_failed_and_unfinished_requests_on_resume(tmp_path):
    path = tmp_path / "ledger.jsonl"
    reported = {"prompt_tokens": 100, "prompt_cache_hit_tokens": 75, "completion_tokens": 20}
    assert token_cost(reported, peak=False) == 10_650
    with Budget(path, 2, "test") as meter:
        first = meter.start("01:decision", payload(), 100)
        meter.finish(first, reported, 1, 200)
        second = meter.start("01:teaching", payload(), 100)
        child = subprocess.run([sys.executable, "-c",
            "from pathlib import Path; import sys; sys.path.insert(0, sys.argv[2]); from live_guard import Budget; "
            "exec('with Budget(Path(sys.argv[1]), 2, \"test\"):\\n    pass')",
            str(path), str(Path(__file__).resolve().parent)], capture_output=True, text=True, timeout=10)
        assert child.returncode != 0 and "Ledger already in use" in child.stderr
    with Budget(path, 2, "test") as reopened:
        assert reopened.used == 2
        assert reopened.peak == 21_300 + reopened.started[second]["reserve_units"]
        with pytest.raises(OutboundRejected):
            reopened.start("02:decision", payload(), 100)
    with pytest.raises(OutboundRejected):
        with Budget(path, 2, "unrelated"):
            pass


def test_overlap_never_finishes_or_releases_the_active_request(tmp_path):
    async def exercise(meter):
        sent, release = asyncio.Event(), asyncio.Event()

        async def respond(_):
            sent.set()
            await release.wait()
            return http.Response(200, json={"id": "fixture", "model": MODEL, "choices": [{
                "index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "{}"},
            }], "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}})

        async def request():
            async with chat_model.chat_model((ENDPOINT, "offline-only", MODEL), 3) as model:
                return await model._client.chat.completions.create(
                    messages=payload()["messages"], model=MODEL, max_tokens=550)

        with guarded_chat(ENDPOINT, meter, lambda: "01", lambda _: None, transport=http.MockTransport(respond)):
            active = asyncio.create_task(request())
            try:
                await asyncio.wait_for(sent.wait(), 1)
                with pytest.raises(OutboundRejected, match="Concurrent"):
                    await request()
                assert meter.used == 1 and meter.finished == {}
            finally:
                release.set()
                await active
            assert meter.finished[1]["usage"]["total_tokens"] == 120 and meter.finished[1]["status"] == 200
            with pytest.raises(OutboundRejected, match="ceiling"):
                await request()

    with Budget(tmp_path / "ledger.jsonl", 1, "test") as budget:
        asyncio.run(exercise(budget))


def test_resume_requires_original_authorization_history(tmp_path):
    archived = tmp_path / "archive.jsonl"
    with Budget(archived, 2, "test") as meter:
        meter.start("01:decision", payload(), 100)
    resumed = tmp_path / "resume.jsonl"
    for path in (archived, resumed):
        with pytest.raises(OutboundRejected):
            with Budget(path, 2, "test", archive=archived):
                pass
    resumed.touch()
    with pytest.raises(OutboundRejected, match="archived authorization history"):
        with Budget(resumed, 2, "test", archive=archived):
            pass
