"""Loopback-only OpenAI-compatible fixture for the G3 deployment/browser check."""
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


FIRST = "先区分强边与弱边。\n\n"
REST = """
- **强边**由高阈值选出
- 弱边需与强边连通：$x^2$

$$
\\sum_{i=1}^{n} x_i
$$

```html
<img src="https://invalid.example/code"> """ + "pixel_value_" * 20 + """
```

<img src="https://invalid.example/html">
![远程图片](https://invalid.example/picture) [危险链接](javascript:alert%281%29)

教学示例结束。"""


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if (self.path != "/v1/chat/completions" or self.headers.get("Authorization") != "Bearer fixture-only"
                or request.get("stream") is not True or request.get("tools")):
            self.send_error(400)
            return
        question = request["messages"][-1]["content"]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def chunk(delta, reason=None):
            self.wfile.write(("data: " + json.dumps({
                "id": "local-test", "object": "chat.completion.chunk", "created": 1, "model": "local-fixture",
                "choices": [{"index": 0, "finish_reason": reason, "delta": delta}],
            }) + "\n\n").encode())
            self.wfile.flush()

        try:
            chunk({"role": "assistant", "content": FIRST})
            time.sleep(75 if "超时样例" in question else 12 if "中断样例" in question else 2.5)
            chunk({"content": REST + ("\n\n边缘像素。\n" * 60 if "长回答" in question else "")})
            chunk({}, "stop")
            self.wfile.write(b"data: [DONE]\n\n")
        except (BrokenPipeError, ConnectionResetError):
            pass


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 19436), Handler) as server:
        server.serve_forever()
