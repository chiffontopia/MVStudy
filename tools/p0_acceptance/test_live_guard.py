"""Purely local guards; this module cannot make a model request."""

import json
from types import SimpleNamespace

import pytest

from live_guard import Budget, ENDPOINT, MODEL, OutboundRejected, check_wire, token_cost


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
    meter = Budget(path, 2, "test")
    first = meter.start("01:decision", payload(), 100)
    reported = {"prompt_tokens": 100, "prompt_cache_hit_tokens": 75, "completion_tokens": 20}
    assert token_cost(reported, peak=False) == 10_650
    meter.finish(first, reported, 1, 200)
    second = meter.start("01:teaching", payload(), 100)
    reopened = Budget(path, 2, "test")
    assert reopened.used == 2
    assert reopened.peak == 21_300 + reopened.started[second]["reserve_units"]
    with pytest.raises(OutboundRejected):
        reopened.start("02:decision", payload(), 100)
    with pytest.raises(OutboundRejected):
        Budget(path, 2, "unrelated")
