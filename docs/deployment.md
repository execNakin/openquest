# OpenQuest deployment

## Vercel: one project, one deployment

This project deploys its Rust HTTP server, Python scientific workers and web UI together from the root `Dockerfile`. Vercel routes the site and `/api/*` to that container, so no separate backend host or `OPENQUEST_API_ORIGIN` is needed. Vercel's Container Runtime is currently beta. The container listens on port 80. Set `NVIDIA_API_KEY` as a server-side Vercel environment variable for live model requests. Never put the key in `web/`, a `NEXT_PUBLIC_*` variable, or a committed `.env` file. The checked-in `.env.example` documents the local key setting.

### Deployment steps

1. Import the repository into Vercel with the repository root as the project root. The checked-in `vercel.json` declares the `openquest` container service and routes the site to it.
2. Add `NVIDIA_API_KEY` in Vercel Project Settings → Environment Variables for the environments you use.
3. Add `GENESIS_PUBLIC_ORIGIN` with the exact HTTPS origin users open, such as `https://your-project.vercel.app` (no trailing slash). This enables same-origin checks and the hosted access gate.
4. Add `GENESIS_ACCESS_PASSWORD` with a random password of at least 24 printable ASCII characters and no spaces. Generate it locally with `openssl rand -hex 32`, then paste it directly into Vercel's Environment Variables form. The browser uses the username `openquest` and this password for the Basic Auth prompt. Never put it in the repo or share it in chat.
5. Redeploy after adding the variables. Check the deployment URL and `/api/system` to confirm the app responds. Do not set `OPENQUEST_API_ORIGIN`.

## Data and runtime limits

The application uses SQLite and writes run, investigation, chat and literature files under `/app/runtime`. Vercel Container Functions do not provide durable or shared local storage. Data may disappear when an instance is replaced, and separate scaled instances may not see each other's data. Treat each session as temporary, export any result you need before leaving, and do not use this deployment for records that must survive restarts or be shared across concurrent instances. Long-running research jobs can also be interrupted when a container scales down. Use a persistent host and volume if those guarantees become necessary.

The app is for research education with synthetic data; do not enter patient records or personal genetic information. It does not provide diagnosis or treatment recommendations. Vercel provides HTTPS for the public deployment. Hosted deployments require both `GENESIS_ACCESS_PASSWORD` and `GENESIS_PUBLIC_ORIGIN`; startup fails closed if either is missing or invalid. This keeps the app's Basic Auth and same-origin protections enabled.

## Local development

For local development, use the commands in the project README. This section does not require a separate backend deployment: the root Dockerfile runs the complete app when used as a container.

## Validation

Run `cargo build --locked --release` and `uv run python scripts/deployment_smoke.py` after `uv sync --locked --extra dev` to check the backend on disposable synthetic data. Do not use real participant or patient data.
