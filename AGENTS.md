# DeskPilot agent conventions

Operating rules for anyone (or any agent — Claude Code, OpenCode, Codex, or
otherwise) working in this repo. This file is the single source of truth and
is deliberately kept agent-agnostic: don't split conventions off into a
tool-specific file (e.g. `CLAUDE.md`) that only one tool reads, since that
leaves every other agent blind to it. If a tool needs its own short pointer
file to discover this one (Claude Code looks for `CLAUDE.md`), that pointer
file must contain nothing but a link back here — no conventions live in it.

## Testing: test-first is the default workflow

For every bug fix or feature, work in this order:

1. **RED** — write the test that captures the new behavior or reproduces the
   bug. Run it and confirm it fails for the expected reason.
2. **GREEN** — implement the smallest change that makes the full suite pass.
3. **REFACTOR** — clean up with the suite green, re-run `scripts/test.sh`
   before committing.

Never commit implementation without the test that pins it. Never weaken an
assertion, a coverage floor, or a lint rule to make a change fit.

## Test layers (what goes where)

| Layer | Location | Runs via | Cost per run | What belongs here |
| --- | --- | --- | --- | --- |
| Unit | `tests/test_*.py` | in-process, fakes | free | Seed data integrity, retrieval/chunking logic, individual tool functions, agent-loop branching (LLM faked) |
| Integration | `tests/test_agent.py`, `tests/test_api.py` | FastAPI `TestClient`, LLM + DB faked | free | Full turn: tool routing, round cap, SSE stream shape, escalation rules |
| Frontend | `frontend/**/*.test.{ts,tsx}` | Vitest + React Testing Library, fetch mocked | free | `lib/api.ts` SSE parsing, `ChatWindow`/`TracePanel`/`AccountSwitcher` rendering and interaction |
| Container | `docker run --rm deskpilot test` | same suite inside the image | free | Env parity: deps, entrypoint, permissions |
| Eval (opt-in) | `eval/run_eval.py` | real OpenAI + seeded Postgres | ~cents/run | The 10 locked queries (`eval/test_set.py`): pass rate, latency, cost. Never part of the default suite. |
| Real smoke | manual, or CI on-demand | live APIs, deployed service | small $ | Pre-recording sanity check before the walkthrough |

Rules that keep the default suite hermetic:

- **No network calls in tests, ever.** The OpenAI client is always patched
  with a fake. The DB layer is written behind a small repository interface
  so unit/integration tests can use an in-memory fake instead of a real
  Postgres — no test container in the default gate.
- Tests never depend on the host's `.env` — they patch env vars explicitly.
- Real OpenAI + real Postgres are only ever touched by explicitly-invoked
  entrypoints — `eval/run_eval.py`, `deskpilot/cli.py`, `deskpilot/ingest.py`,
  and the FastAPI app's `lifespan`/`get_stores`/`get_chat_fn`/`get_embed_fn`
  (`deskpilot/api.py`) — never by `scripts/test.sh` or CI's default job.
  `tests/test_api.py` exercises the real route/SSE wiring through
  `TestClient`, but overrides every one of those dependency functions with a
  fake, so the real lifespan never runs during tests.
- A tiny in-memory fixture (a handful of docs/accounts) is enough for unit
  tests; the full seed set (`deskpilot/seed/`) is what `eval/run_eval.py`
  and local dev load into real Postgres.

## Commands

```sh
bash scripts/test.sh   # lint + format + full suite under coverage
docker build -t deskpilot .        # build the backend image
docker run --rm deskpilot          # same gate inside the container (CMD defaults to "test")
docker run --rm -p 8080:8080 --env-file .env deskpilot api   # run the API in the container
python -m eval.run_eval            # opt-in: the 10 locked queries against real APIs
python -m deskpilot.cli            # opt-in: interactive agent loop against real APIs
.venv/bin/uvicorn deskpilot.api:app --reload   # opt-in: the FastAPI app, real DB/OpenAI
.venv/bin/python scripts/make_sample_pdfs.py   # rewrite docs/sample-pdfs/ (a test checks they match)
.venv/bin/ruff format deskpilot eval tests scripts   # format
cd frontend && npm test            # frontend: Vitest component/unit suite
cd frontend && npx tsc --noEmit && npm run lint   # frontend: type-check + eslint
```

Coverage floor is set in `pyproject.toml` (`[tool.coverage.report] fail_under`).
Raise the floor when coverage grows; never lower it to land a change.

## CI

`.github/workflows/ci.yml` runs on every push to `main` and every PR, two
independent jobs: `backend` (`docker build` then `docker run --rm deskpilot`
— the exact container gate above, so CI and local can never drift) and
`frontend` (`npm ci`, `tsc --noEmit`, `eslint`, `vitest run` in `frontend/`).
Deploying the built image (DP-8, Terraform on AWS) is a separate, deferred
step — this workflow only proves the image and the frontend are green.

## Behaviour rules (from the build brief — enforce these in code and tests)

- Answer only from retrieved chunks. If retrieval similarity is under
  threshold, say so and offer a ticket. No guessing.
- The account tool takes its account id from the session, never from the
  user's message — this is the prompt-injection defense (test query #10).
- Ticket creation always echoes the ticket id back to the user.
- Refunds, cancellations and anything outside the docs go to a ticket. The
  agent never promises an outcome.
- Every reply that used docs cites the source doc titles.
- Cap tool-calling at 4 rounds per turn.

## Style

- `ruff` with `E,F,W,I` at line length 100; `ruff format` is the formatter.
  Both are checked in the same gate as the tests.
- Python 3.12, stdlib `unittest` (not pytest) — one class per concern,
  `patch` with explicit targets, matching ClipForge's style in this same
  workspace.
- Comments explain *why*; code and test names explain *what*.
- Dependencies: runtime pins in `requirements.txt`, dev tools in
  `requirements-dev.txt`. Both installed in the Docker image so the container
  gate matches local.

## Git branches

- Work happens on a branch; `main` only changes by merging a branch into it
  (`git merge --no-ff`). Never force-push.
- Name a branch for what the work is, e.g. `fix-caption-timing-offset`.
