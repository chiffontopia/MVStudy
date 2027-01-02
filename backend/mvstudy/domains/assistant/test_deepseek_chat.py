"""G3 keeps its logical instructions when speaking DeepSeek Chat Completions."""

import asyncio
import json
from importlib import import_module
from time import monotonic

import pytest

from . import chat_model
from .case_discovery import CASE_PROFILES, discovery_dictionary
from .guided_tools import _batch, _decide
from .learning_context import decision_input


@pytest.mark.parametrize("endpoint,compatible", [
    ("https://api.deepseek.com", True),
    ("https://fixture.invalid", False),
])
def test_g3_decision_speaks_the_configured_provider_protocol(monkeypatch, endpoint, compatible):
    client = chat_model.DefaultAsyncHttpxClient
    http = import_module(client.__mro__[1].__module__.split(".")[0])
    sent = []

    def response(request):
        sent.append(json.loads(request.content))
        return http.Response(200, json={
            "id": "fixture", "model": "deepseek-flash", "choices": [{
                "index": 0, "finish_reason": "stop",
                "message": {"role": "assistant", "content": '{"mapping":null,"needs":[],"calls":[]}'},
            }],
        })

    monkeypatch.setattr(chat_model, "DefaultAsyncHttpxClient",
                        lambda **kw: client(transport=http.MockTransport(response), **kw))
    inputs, _, counts = decision_input({}, (), [], "什么是梯度？", role="student", aliases=[])
    assert asyncio.run(_decide((endpoint, "offline-only", "deepseek-flash"), inputs, counts, set(), {},
                               [], monotonic() + 20, None, None)) == {"mapping": None, "needs": [], "calls": []}
    body, = sent
    messages = body["messages"]
    if compatible:
        assert body["thinking"] == {"type": "disabled"}
        assert [m["role"] for m in messages] == ["system", "user"]
        assert all(text in messages[0]["content"] for text in ("只判断要查什么", "resources", "available_tools"))
    else:
        assert "thinking" not in body
        assert [m["role"] for m in messages] == ["system", "developer", "developer", "user"]


def test_valid_discovery_focus_reads_its_approved_lesson_even_without_a_model_call():
    scope = {key: CASE_PROFILES[key][1] for key in ["cv-11-canny"]}
    dictionary = discovery_dictionary(scope)
    response = {"mapping": {"kind": "learn", "primary": "hysteresis_thresholding", "related": []},
                "needs": [], "calls": []}
    _, needs, batch, aliases, sources, _ = _batch(response, dictionary, scope, {}, {"read_course"}, set(), 0)
    assert needs == {"read_course"}
    assert batch == [("read_course", (("read_course", "case_1"),))]
    assert aliases == {"case_1": {"case_id": "cv-11-canny", "version": 1}}
    assert sources["cv-11-canny"][2] == ["lecture", "从强边出发追踪弱边"]
    assert _batch(response, dictionary, scope, {}, set(), set(), 0)[2] == []
