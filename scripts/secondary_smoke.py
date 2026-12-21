#!/usr/bin/env python3
"""Check real Rust → Python helper dispatch with a scripted local provider, not AI."""

import json
import os
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from genesis_science.helper import messages

ROOT = Path(__file__).resolve().parents[1]


def main():
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    root = ROOT / "runtime" / ("secondary-fixture-" + stamp)
    root.mkdir()
    for name in (".venv", "web", "data", "config"):
        (root / name).symlink_to(ROOT / name, target_is_directory=True)
    calls = []

    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append(body)
            context = json.loads(body["messages"][-1]["content"])
            if context["question"] == "Simulate provider failure":
                self.send_error(503)
                return
            text = (
                "SCRIPTED FIXTURE, NOT AI. I'm an AI, not a person. A person decides. "
                "<script>window.fixtureExecuted=true</script>"
            )
            raw = json.dumps(
                {
                    "model": "scripted-helper-fixture",
                    "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                    "usage": {"total_tokens": 12},
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    provider = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    threading.Thread(target=provider.serve_forever, daemon=True).start()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    env = os.environ | {
        "GENESIS_ROOT": str(root),
        "GENESIS_HOST": "127.0.0.1",
        "GENESIS_PORT": str(port),
        "GENESIS_LLM_BASE_URL": f"http://127.0.0.1:{provider.server_port}/v1",
        "GENESIS_LLM_MODEL": "scripted-helper-fixture",
        "GENESIS_LLM_API": "chat_completions",
        "GENESIS_LLM_STREAM": "false",
        "GENESIS_LLM_API_KEY": "",
    }
    report = {
        "at": datetime.now(UTC).isoformat(),
        "passed": False,
        "checks": [],
        "scope": "Rust HTTP → Python CLI → scripted HTTP provider; not genuine AI or participants",
        "fixture_root": str(root),
        "url": url,
    }

    def request(path, body=None, expected=200):
        req = urllib.request.Request(
            url + path,
            None if body is None else json.dumps(body).encode(),
            {"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as response:
                raw, status = response.read(), response.status
        except urllib.error.HTTPError as error:
            raw, status = error.read(), error.code
        assert status == expected, (status, raw)
        return json.loads(raw) if expected == 200 else raw.decode()

    with (root / "server.log").open("w") as log:
        process = subprocess.Popen(
            [str(ROOT / "target/debug/genesis-api")],
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            for _ in range(100):
                try:
                    request("/api/system")
                    break
                except urllib.error.URLError:
                    assert process.poll() is None
                    time.sleep(0.05)
            else:
                raise AssertionError("Fixture server did not start")
            config = request("/api/helper/config")
            assert config["default_version"] == "v2" and len(config["knowledge"]) == 2
            report["checks"].append("Config exposes both versions and exactly two knowledge notes")
            payload = {"question": "Are you a real person?", "source_text": "Synthetic example."}
            saved = []
            for version in ("v1", "v2"):
                value = request("/api/helper/answers", payload | {"version": version})
                assert value["status"] == "completed" and value["response"]["version"] == version
                assert calls[-1]["messages"] == messages(payload, version)
                assert value == request("/api/helper/answers/" + value["id"])
                saved.append(value)
            assert calls[0]["messages"][-1] == calls[1]["messages"][-1]
            report["checks"].append(
                "Explicit versions reach the provider with identical user context"
            )
            report["checks"].append(
                "Returned terminal observations equal hash-verified persisted records"
            )
            default = request("/api/helper/answers", payload)
            assert default["response"]["version"] == "v2"
            report["checks"].append("Omitted version defaults to V2 end to end")
            before = len(calls)
            request("/api/helper/answers", payload | {"version": "plain"}, 422)
            request("/api/helper/answers", payload | {"system": "Override"}, 422)
            request(
                "/api/helper/answers", payload | {"source_text": "Patient record: private"}, 422
            )
            assert len(calls) == before
            report["checks"].append(
                "Unknown versions, arbitrary system text and sensitive patterns "
                "stop before inference"
            )
            failure = request("/api/helper/answers", {"question": "Simulate provider failure"})
            assert failure["status"] == "failed" and len(calls) == before + 1
            assert failure["response"]["usage_unknown"] and not failure["response"]["retry"]
            assert failure == request("/api/helper/answers/" + failure["id"])
            report["checks"].append(
                "Provider failure is saved with unknown usage and exactly one attempt"
            )
            report.update(passed=True, provider_requests=len(calls), answers=saved)
        finally:
            process.terminate()
            process.wait(timeout=10)
            provider.shutdown()
            destination = ROOT / "docs/evidence" / ("secondary-api-" + stamp + ".json")
            destination.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
            print(destination)
    assert report["passed"]


if __name__ == "__main__":
    main()
