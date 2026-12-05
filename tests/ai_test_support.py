"""Local-only HTTP fixtures; tests never contact an actual AI provider."""

import configparser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from queue import Queue
import threading

RESULT = {"客户类型": "B端批发", "采购意向": "高：明确询问批发报价", "预计金额": "5000 USD", "下一步动作": "确认数量并提供报价"}


def response_body(result=None, finish_reason="stop", refusal=None):
    return json.dumps({"choices": [{"finish_reason": finish_reason, "message": {
        "content": json.dumps(RESULT if result is None else result, ensure_ascii=False), "refusal": refusal,
    }}]}, ensure_ascii=False).encode("utf-8")


def write_config(path, *, base_url="https://api.openai.com/v1", api_key="test-only%key", **options):
    parser = configparser.ConfigParser(interpolation=None)
    parser["ai"] = {
        "api_key": api_key, "base_url": base_url, "model": "test-model",
        "response_format": "json_schema", "timeout_seconds": "2", **options,
    }
    with path.open("w", encoding="utf-8") as output:
        parser.write(output)


class LocalAIEndpoint:
    def __init__(self):
        self.responses = Queue()
        self.requests = Queue()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                owner.requests.put((self.path, dict(self.headers), json.loads(body)))
                status, payload, delay, headers = owner.responses.get(timeout=3)
                threading.Event().wait(delay)
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(payload)))
                    for key, value in headers.items():
                        self.send_header(key, value)
                    self.end_headers()
                    self.wfile.write(payload)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=lambda: self.server.serve_forever(poll_interval=0.01), daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}/v1"

    def enqueue(self, status=200, body=None, delay=0, headers=None):
        self.responses.put((status, response_body() if body is None else body, delay, headers or {}))

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
