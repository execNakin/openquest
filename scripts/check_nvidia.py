"""Send one synthetic JSON prompt to NVIDIA without printing model output or secrets."""

import json
import os
import sys
from getpass import getpass
from pathlib import Path

from genesis_science.agents import request_model
from genesis_science.common import GateError

env = Path(__file__).resolve().parents[1] / ".env"
if env.is_file():
    for line in env.read_text().splitlines():
        name, _, value = line.partition("=")
        if name.startswith("GENESIS_LLM_") or name == "NVIDIA_API_KEY":
            os.environ.setdefault(name, value.strip().strip("\"'"))

model = "nvidia/nemotron-3-ultra-550b-a55b"
os.environ.setdefault("GENESIS_LLM_BASE_URL", "https://integrate.api.nvidia.com/v1")
os.environ.setdefault("GENESIS_LLM_MODEL", model)
os.environ.setdefault("GENESIS_LLM_STREAM", "true")
os.environ.setdefault("GENESIS_LLM_API", "chat_completions")
if (
    os.getenv("GENESIS_LLM_BASE_URL") != "https://integrate.api.nvidia.com/v1"
    or os.getenv("GENESIS_LLM_MODEL") != model
    or os.getenv("GENESIS_LLM_API") != "chat_completions"
    or os.getenv("GENESIS_LLM_STREAM") != "true"
):
    raise SystemExit("Expected the NVIDIA streaming configuration from README.md")
if not os.getenv("NVIDIA_API_KEY") and not os.getenv("GENESIS_LLM_API_KEY"):
    key = os.getenv("NVIDIA_API_KEY")
    if not key and sys.stdin.isatty():
        key = getpass("NVIDIA API key (hidden, single check only): ").strip()
    if key:
        os.environ["GENESIS_LLM_API_KEY"] = key
try:
    text, metadata = request_model(
        [{"role": "user", "content": 'Return only the JSON object {"ok":true}.'}],
        structured=True,
        timeout_seconds=55,
    )
    if json.loads(text) != {"ok": True} or metadata["response_model"] != model:
        raise SystemExit("Unexpected JSON or response model")
except GateError as error:
    raise SystemExit(f"{error.code} - {error}") from None
except ValueError:
    raise SystemExit("Invalid JSON from NVIDIA") from None
print("NVIDIA streaming JSON and returned model verified")
