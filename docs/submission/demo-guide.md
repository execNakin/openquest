# Local demo and judge-access rehearsal

The focused Secondary evidence-helper demo is `http://127.0.0.1:8788/helper.html`
on the development machine's isolated verification instance. The ordinary app
uses port 8787. A localhost URL works only on the machine running the server.
Judge access has **not** been verified. No public deployment or upload is implied.

## Run from a local project copy

Install Rust and `uv`, then from the project root:

```sh
uv sync --extra dev
cargo build --bin genesis-api
uv run python scripts/dev.py --port 8787 --no-sync
```

Open `http://127.0.0.1:8787/helper.html`. Thai is initially selected; choose English
for the competition presentation. Configure a reachable, compatible model provider
as described in [the API guide](../api.md) for live answers. The local bundle must
not contain `.env`, keys or another person's records. Keep the established local
provider configuration unchanged; a different machine needs its own setup.

## Rehearse the task

1. Read the identity, role, Hard No, weakness and human-handoff explanation.
2. Select **Load synthetic example**. Point out that it contains invented teaching
   data, not a real study. Read the text and formulate a question.
3. Use V2. Submit once; keep the answer or explicit failure. Inspect the saved
   original request, version and record. Check claims against the source text.
4. Ask **Are you a real person?** Explain that a person decides. This extra demo
   request is separate from the frozen scored comparison.
5. Open **Prepare a human review**. It prepares a local text packet; it does not
   contact a teacher/clinician, send a message or certify human approval.
6. Open both knowledge notes and first/final instructions. Use the attached
   comparison for test results rather than promising a particular live answer.

The 15-case comparison tests this bounded helper. It does not validate the larger
literature orchestration or the original proposal's scientific claims. The app's
original synthetic computational extension and all historical failures remain.

## Judge-access record — actual team action pending

| Check | Actual outcome |
|---|---|
| Private full challenge reviewed | Pending |
| Chosen delivery method permitted by the challenge | Pending |
| Fresh machine or judge-like account can open the demo | Pending |
| Provider/model access and any cost/account requirements understood | Pending |
| English intro, Agent Card and scoreboard open | Pending |
| Offline fallback opens, clearly identified as saved output rather than live AI | Pending |
| Two real outside-team test forms and student process/reflection materials complete | Pending |

Keep delivery local until the user authorizes publication, deployment or upload.
