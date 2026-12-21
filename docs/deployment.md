# OpenQuest deployment

The current app shares one workspace, saved history and provider budget. Use it with a trusted group. Vercel serves JS, CSS and the icon. It proxies HTML and `/api/*` to one persistent Rust service over HTTPS. HTML requests initiate browser Basic authentication before the page calls the API. Python workers, SQLite and run files live on the service. Local loopback development still works without a password.

## GitHub

Create an empty private repository and set `origin` to its URL. Push `main` with `git push -u origin main`. Review Actions before releasing. The workflow runs offline tests, a synthetic full-stack smoke test and container checks. No model key is needed. Local data, reviewer files, evidence, process logs and submissions in PDF or Word format stay outside Git. A new server starts empty.

## Backend

1. Deploy the root Dockerfile to a single long-running Linux container with TLS termination. Attach a persistent volume at `/app/runtime` writable by UID 10001. Take backups of that entire directory with the service stopped. Drain active work before updating. Restore to a separate instance to test recovery.
2. Use the image's `GENESIS_HOST=0.0.0.0`. The service uses the host's `PORT` or 8787 unless `GENESIS_PORT` overrides it. Use TCP health checks. The API returns 401 to anonymous HTTP requests.
3. Set `GENESIS_PUBLIC_ORIGIN` to the final Vercel HTTPS origin without a trailing slash. Set `GENESIS_ACCESS_PASSWORD` to a random secret such as the output of `openssl rand -hex 32`. Login is `openquest`. Keep TLS on both public endpoints. Apply request limits at the hosting edge.
4. Set only `NVIDIA_API_KEY` for model access in the backend's private environment settings. The service defaults to NVIDIA's endpoint and Nemotron model. `GENESIS_PUBLIC_ORIGIN` and `GENESIS_ACCESS_PASSWORD` are hosting security settings, not entries in the local `.env`. Leave Discord unset until a replacement webhook is available. Never copy the local `.env` into a build.

## Vercel

Import the repo at its root using Other and the checked-in `vercel.json`. Leave output directory overrides off. Set only `OPENQUEST_API_ORIGIN` to the HTTPS container origin, for example `https://api.example.org`. Use separate staging origins, credentials and storage for previews. Deploy both services from the same revision.

To inspect local output run `OPENQUEST_API_ORIGIN=https://api.example.org node scripts/vercel-build.mjs`. The result uses Build Output API v3. Run `cargo build --locked --release` and `uv run python scripts/deployment_smoke.py` after `uv sync --locked --extra dev` to check the backend on disposable synthetic data.

## Hosted acceptance

Run `uv run python scripts/check_nvidia.py` with the backend configuration to verify one live synthetic request. The command checks streamed JSON and the returned model ID. When `GENESIS_LLM_API_KEY` is empty, the checker accepts `NVIDIA_API_KEY` or prompts privately in an interactive terminal. A key entered at the prompt lasts only for that check.

Open the final URL in a private browser window. Verify the login prompt and `/api/system`, then create a synthetic investigation, observe progress events and polling, export a bundle and reopen history after a service restart. Verify the proxy preserves Authorization, Origin, query strings and streaming responses. Check a long answer and the largest expected upload against proxy time and body limits. Avoid retrying a timed-out action until its saved state is known. Never retry a consumed holdout. Verify a synthetic model request succeeds before relying on live mode. A configured model name alone does not confirm provider access.
