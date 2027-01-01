"""Loopback upstream for testing the real Chat Completions adapter."""

import json
import sys
from time import sleep
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class DiscoveryUpstream(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if (self.path != "/v1/chat/completions" or body.get("tools")
                or self.headers.get("Authorization") != "Bearer fixture-only"):
            self.send_error(400)
            return
        self.server.calls.append(body)
        if not body.get("stream"):
            proposal = self.server.plans.pop(0) if self.server.plans else self.server.mapping
            if "kind" in proposal:
                read = proposal["kind"] in {"learn", "use", "compare"}
                proposal = {"mapping": proposal, "needs": ["read_course"] if read else [],
                            "calls": [{"tool": "read_course", "target": "recommended"}] if read else []}
            response = {
                "id": "fixed", "object": "chat.completion", "created": 1, "model": "fixture",
                "choices": [{"index": 0, "finish_reason": "stop", "message": {
                    "role": "assistant", "content": json.dumps(proposal, ensure_ascii=False),
                }}],
            }
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(response).encode())
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        reply = "弱边能连到强边才会保留。"
        if self.server.compare:
            evidence = [json.loads(item["content"]) for item in body["messages"]
                        if item["content"].startswith('{"course_excerpts":')]
            if evidence and len(evidence[0].get("algorithm_facts", [])) == 2:
                reply = "第 9 课把双阈值之间的边缘分为灰色，第 11 课只保留连到强边的弱边。打开对应案例，点击「启动实验」。"
            sleep(1.2)
        for delta, reason in [
            ({"role": "assistant", "content": reply}, None), ({}, "stop"),
        ]:
            chunk = {"id": "fixed", "object": "chat.completion.chunk", "created": 1, "model": "fixture",
                     "choices": [{"index": 0, "finish_reason": reason, "delta": delta}]}
            self.wfile.write(("data: " + json.dumps(chunk) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")


def upstream(port=0, *, compare=False):
    server = ThreadingHTTPServer(("127.0.0.1", port), DiscoveryUpstream)
    server.compare = compare
    server.calls = []
    server.plans = []
    server.mapping = {"kind": "learn", "primary": "hysteresis_thresholding", "related": []}
    if compare:
        server.mapping = {
            "mapping": {"kind": "compare", "primary": "hysteresis_thresholding",
                        "related": ["dual_threshold_classification"]},
            "needs": ["read_course", "list_algorithms"],
            "calls": [{"tool": tool, "target": "recommended"} for tool in ["read_course", "list_algorithms"]],
        }
    return server


if __name__ == "__main__":
    with upstream(int(sys.argv[1]), compare=sys.argv[2:] == ["compare"]) as server:
        server.serve_forever()
