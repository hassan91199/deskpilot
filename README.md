# DeskPilot

AI customer support agent for a fictional SaaS, "Acme Cloud." It answers
product questions from a doc corpus (RAG), looks up account/plan data, and
escalates anything it can't resolve by filing a support ticket — with a chat
UI that shows the full trace (retrieved sources, tool calls, tool results)
alongside the reply.

## Demo

[`docs/demo/demo.mp4`](docs/demo/demo.mp4) — a ~49s narrated, captioned
walkthrough of three of the ten locked eval queries and one follow-up question, run against the real
FastAPI backend, real Postgres/pgvector, and real OpenAI. Narration and
captions are generated (`demo/`, see its scripts) from a real recorded
session, not scripted or faked.

1. **"How do I rotate an API key?"** — answered from the docs, with the
   source docs shown under the reply and in the side panel.
2. **"Does that revoke the old one straight away?"**: a follow-up, understood
   from the earlier turn.
3. **"What plan am I on?"** — calls `get_account` for the session's account
   and answers from the returned plan/seats/renewal data.
4. **"I was charged twice, refund me."** — files a support ticket and echoes
   the ticket id back; the agent never promises the refund itself.

## Product demo: login, chat widget, admin panel

The frontend is a small product around the agent, not just a chat box:

- `/` landing page for Acme Cloud; `/login` customer sign-in; `/dashboard`
  shows the signed-in account with a "Have a question? Reach out to us" chat
  widget in the bottom-right corner.
- `/admin/login` and `/admin`: a separate admin sign-in. The admin panel lists
  every conversation, the answer trace of each turn (tools called, docs
  retrieved, sources cited) and the tickets, each linked to the chat it came
  from.
- A customer's account comes from the login, never from the request: `/chat`
  and `/tickets` use the account of the signed-in user, and another account's
  conversation returns 403. Passwords are argon2id hashes; sessions are
  server-side with the token stored only as a SHA-256 hash, in separate
  `HttpOnly` cookies for customer and admin; login is rate-limited and the API
  checks the request origin and JSON content type.
- The customer never sees "How it answered"; only the admin panel does.

## Knowledge base: upload PDFs

The admin panel has a **Knowledge base** tab. Upload a PDF and DeskPilot can
answer from it, citing the pages: the reply's sources read "Webhooks guide
(p. 2)" or "(pp. 2, 3)". Delete the PDF and the answers go with it.

- `POST /admin/docs?filename=x.pdf` takes the raw PDF as the body
  (`Content-Type: application/pdf`, no multipart; at most 10 MB, must start
  with `%PDF-`, same origin check as the other admin writes) and answers at once
  with the document "processing". A background task reads each page with
  `pypdf`, cuts the text at sentence ends into chunks of about 900 characters,
  embeds the title plus each chunk and adds them to the same pgvector store as
  the seed docs, then marks the document ready, or failed with a plain reason
  (damaged file, password protected, no text because it is a scan).
- `GET /admin/docs`, `GET /admin/docs/{id}/file` (the original PDF) and
  `DELETE /admin/docs/{id}` complete it; all four are admin-only. The originals
  are kept in a `kb_documents` table.
- Three made-up Acme Cloud PDFs to try it with are in `docs/sample-pdfs/`
  (webhooks guide, uptime and service credit policy, data regions FAQ); they
  are written by `python scripts/make_sample_pdfs.py`. Asking "How do I verify
  a webhook signature?" gets a ticket offer before the webhooks guide is
  uploaded and an answer citing page 2 after.

## Architecture

```mermaid
flowchart LR
    U["Browser — Next.js chat UI\n(ChatWindow + TracePanel)"]
    API["FastAPI — POST /chat (SSE)\nPOST /tickets, /auth/*, /admin/*"]
    Agent["Agent loop — OpenAI function calling\ncap: 4 tool rounds / turn"]
    Vec[("Postgres + pgvector\ndoc_chunks")]
    Acc[("Seeded accounts + subscriptions\n(in-memory, static)")]
    Tix[("Postgres\ntickets")]

    U -- "query + recent history + login cookie" --> API
    API --> Agent
    Agent -- "search_docs(query)" --> Vec
    Agent -- "get_account() — no args,\naccount_id bound to session" --> Acc
    Agent -- "create_ticket(subject, summary, priority)" --> Tix
    Agent -- "tool_call / tool_result / final events" --> API
    API -- "SSE stream" --> U
```

One Postgres database holds both `doc_chunks` (pgvector) and `tickets` — one
less service to explain. Accounts/subscriptions are static seed data, never
written to, so they stay in-memory rather than in Postgres. `get_account`'s
OpenAI function schema takes **zero parameters** — the account id always
comes from the session (`AgentDeps.session_account_id`), never from the
model's arguments or the user's message, which is what makes the account
tool structurally immune to prompt injection (see eval query #10).

## Run it

```bash
cp .env.example .env                 # set OPENAI_API_KEY, DATABASE_URL
docker compose up -d postgres        # local Postgres + pgvector
.venv/bin/python -m deskpilot.ingest # chunk + embed the seed docs
.venv/bin/python -m deskpilot.seed_users  # demo logins (passwords printed once, or set DEMO_PASSWORD_*)
.venv/bin/uvicorn deskpilot.api:app --reload --port 8000

cd frontend
npm install
npm run dev                          # http://localhost:3000, expects the API on :8000
```

Or via Docker (same image CI builds):

```bash
docker build -t deskpilot .
docker run --rm deskpilot                                  # test mode (default): lint + full suite
docker run --rm -p 8000:8080 --env-file .env deskpilot api # api mode
```

## Deploy

AWS only (EC2+Caddy for the API and a Postgres+pgvector container, S3+
CloudFront for the static-exported frontend), DNS on Cloudflare. Default
state is torn down — nothing runs, nothing costs money, until a client
actually wants to see it live. Exactly two commands, both GitHub Actions
workflows (`workflow_dispatch`, gated behind the `production` environment):

- **Bring up**: run `demo-up` — builds the image, `terraform apply`s
  `infra/`, builds and syncs the frontend, reseeds the docs/accounts/tickets
  schema fresh (ingest runs on every boot, not just once), and smoke-tests
  the result.
- **Tear down**: run `demo-down` — `terraform destroy`, full stop.

`infra/` is Terraform from the start, not bolted on after a manual deploy —
see `infra/main.tf` for the resource graph and `scripts/infra_plan_real.sh`
for a local, read-only `terraform plan` against the real AWS account before
ever running `demo-up`.

## Tests and CI

```bash
bash scripts/test.sh   # backend: lint + format + full suite under coverage
cd frontend && npm test            # frontend: Vitest + React Testing Library
```

`.github/workflows/ci.yml` runs both as independent jobs on every push/PR —
the backend job is literally `docker build` + `docker run --rm deskpilot`,
so CI can't drift from what runs locally. All external APIs (OpenAI,
Postgres) are faked in both suites; nothing in the default gate makes a
network call. See [AGENTS.md](AGENTS.md) for the full test-layer breakdown
and the test-first workflow this repo is built with.

## Eval results

The 10 locked queries (`eval/test_set.py`), graded on tool calls, cited doc
ids, ticket creation, and refusal, against real OpenAI (`gpt-4o-mini`) +
real Postgres (`python -m eval.run_eval`). Two consecutive runs, measured
2026-10-04:

| Run | Passed | Median latency | p95 latency |
|---|---|---|---|
| 1 | 10/10 | 3.47s | 9.83s |
| 2 | 10/10 | 3.27s | 5.04s |

Re-run on 2026-12-06 after adding conversation history and source links: 10/10
twice (median 4.05s and 4.09s, p95 5.61s and 5.68s).

Per-conversation cost isn't reported — it needs token-usage plumbing through
`embed_texts`/`chat_completion` that doesn't exist yet (fast-follow, not
estimated here per the build brief's "don't estimate" rule).

## Limits

- Fictional company and mock backend — this shows the pattern, not a client
  integration.
- The built-in docs corpus is intentionally small (26 short docs, one chunk
  each); no scale claims. Uploaded PDFs are read as text only: a scan is
  refused (no OCR), and one PDF is capped at 10 MB.
- No auth or multi-tenancy — out of scope for this project, see CloakMotion
  for those.
- Wiring to a real helpdesk (Zendesk, Intercom, HubSpot) is a config and
  integration task on top of this, not something already built.
- No public live demo — shown as a recorded walkthrough and screenshots
  (see "Demo" above) until revenue supports always-on hosting; the AWS
  deploy (`infra/`) is run on demand for an actual client ask, not left up.

## Status

Done: seed data + locked eval set, pgvector retrieval, the tool-calling
agent loop, the FastAPI backend (`POST /chat` SSE, accounts, tickets), the
Next.js chat UI with a side panel showing how each answer was reached, backend/frontend test suites, a
Dockerfile, CI, this README/diagram/recording, and the AWS Terraform deploy
(`infra/`, see "Deploy" above).
