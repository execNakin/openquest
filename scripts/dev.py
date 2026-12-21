#!/usr/bin/env python3
"""Run the local Rust server and its Python workers from the project root."""

import argparse
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--no-sync", action="store_true")
    args = parser.parse_args()
    for tool in ("uv", "cargo"):
        if not shutil.which(tool):
            parser.error(f"Install {tool} first; see README.md")
    env = os.environ.copy()
    env["GENESIS_ROOT"] = str(ROOT)
    dot_env = ROOT / ".env"
    if dot_env.is_file():
        for line in dot_env.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key.strip().startswith("GENESIS_") or key.strip() in {
                "NVIDIA_API_KEY",
                "NCBI_API_KEY",
                "NCBI_CONTACT_EMAIL",
                "CROSSREF_CONTACT_EMAIL",
                "OPENALEX_API_KEY",
                "SEMANTIC_SCHOLAR_API_KEY",
            }:
                env.setdefault(key.strip(), value.strip().strip("\"'"))
    if args.port is not None:
        if not 1 <= args.port <= 65535:
            parser.error("port must be 1–65535")
        env["GENESIS_PORT"] = str(args.port)
    if not args.no_sync:
        subprocess.run(["uv", "sync", "--extra", "dev"], cwd=ROOT, check=True)
    if not (ROOT / ".venv/bin/python").exists():
        parser.error("Python environment missing; run uv sync --extra dev")
    os.chdir(ROOT)
    os.execvpe("cargo", ["cargo", "run", "--bin", "genesis-api"], env)


if __name__ == "__main__":
    main()
