"""Loopback upstream for testing the real Chat Completions adapter."""

import json
import sys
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
            response = {
                "id": "fixed", "object": "chat.completion", "created": 1, "model": "fixture",
                "choices": [{"index": 0, "finish_reason": "stop", "message": {
                    "role": "assistant", "content": json.dumps(self.server.mapping, ensure_ascii=False),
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
        for delta, reason in [
            ({"role": "assistant", "content": "弱边能连到强边才会保留。"}, None), ({}, "stop"),
        ]:
            chunk = {"id": "fixed", "object": "chat.completion.chunk", "created": 1, "model": "fixture",
                     "choices": [{"index": 0, "finish_reason": reason, "delta": delta}]}
            self.wfile.write(("data: " + json.dumps(chunk) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")


def upstream(port=0):
    server = ThreadingHTTPServer(("127.0.0.1", port), DiscoveryUpstream)
    server.calls = []
    server.mapping = {"kind": "learn", "primary": "hysteresis_thresholding", "related": []}
    return server


if __name__ == "__main__":
    with upstream(int(sys.argv[1])) as server:
        server.serve_forever()
