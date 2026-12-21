"""Check a release binary against a disposable workspace without loading .env."""

import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import httpx

root = Path(__file__).resolve().parents[1]
origin = "https://quest.example.org"
auth = ("openquest", secrets.token_hex(24))


@contextmanager
def server(workspace, private):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = dict(PATH=os.environ["PATH"], GENESIS_ROOT=str(workspace), GENESIS_PORT=str(port))
    if private:
        env.update(GENESIS_PUBLIC_ORIGIN=origin, GENESIS_ACCESS_PASSWORD=auth[1])
    with subprocess.Popen([root / "target/release/genesis-api"], env=env) as child:
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False) as client:
                for _ in range(100):
                    try:
                        response = client.get("/api/system")
                        break
                    except httpx.ConnectError:
                        if child.poll() is not None:
                            raise
                        time.sleep(0.05)
                else:
                    raise TimeoutError("API startup")
                assert response.status_code == (401 if private else 200)
                yield client
        finally:
            child.terminate()


with tempfile.TemporaryDirectory() as directory:
    workspace = Path(directory)
    for name in [
        ".venv",
        "config",
        "data",
        "web",
        "python",
        "crates",
        "Cargo.toml",
        "Cargo.lock",
        "pyproject.toml",
        "uv.lock",
    ]:
        (workspace / name).symlink_to(root / name)
    with server(workspace, False) as client:
        subprocess.run(
            [
                sys.executable,
                root / "scripts/smoke.py",
                "--url",
                str(client.base_url).rstrip("/"),
                "--output",
                workspace / "smoke.json",
            ],
            check=True,
        )
        saved = client.get("/api/runs").raise_for_status().json()
        assert len(saved["runs"]) == 6
    with server(workspace, True) as client:
        assert client.get("/index.html").status_code == 401
        assert client.get("/index.html", auth=auth).status_code == 200
        assert client.get("/api/runs", auth=auth).raise_for_status().json() == saved
        assert client.post("/api/runs", auth=auth, json={}).status_code == 403
        assert (
            client.post("/api/runs", auth=auth, headers={"Origin": origin}, json={}).status_code
            == 422
        )
    print("Authenticated restart and persistence passed")
