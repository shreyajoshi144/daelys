# Configuration reference

Settings are read from the environment (and `.env` locally) by `core/config.py`. [`.env.example`](../.env.example)
lists every variable with a one-line comment. Anything optional that is missing turns its feature off with a clear
`503 not_configured`; nothing falls back to a fake.

## Required

| Variable | Used by | Meaning |
| --- | --- | --- |
| `APP_DATABASE_URL` | api, worker, seed, replay | Connection as `daelys_app`. **Never** a superuser or the table owner |
| `REDIS_URL` | api, worker | Jobs and rate limits. Default `redis://localhost:6379/0` |
| `JWT_SECRET` | api | HS256 signing secret, at least 32 characters |

## Teams and hosting

| Variable | Default | Meaning |
| --- | --- | --- |
| `DAELYS_MODE` | `self_hosted` | `self_hosted`: one team's copy; the first visitor creates the workspace at `/#/setup`, then invites. `hosted`: anyone creates a workspace at `/#/signup`, and workspaces can't use this server's own keys |
| `DEMO_PUBLIC` | false | Anyone may enter the demo workspace in one click as its owner; its team and AI settings stay fixed |
| `SIGNUP_RATE_LIMIT_PER_HOUR` | 5 | Signups and first-run setups per client IP per hour |
| `DAELYS_SECRETS_KEY` | — | Any long random string; encrypts workspaces' own API keys. Empty: workspaces can't save a key. Keep it stable across deploys |
| `RUN_WORKER_IN_API` | false | Run the job worker inside the API process (one free web service). Compose runs a separate worker instead |
| `MIGRATE_ON_START` | false | Container start: run migrations as the owner, then remove `DATABASE_URL` from the environment |
| `SEED_DEMO_ON_START` | false | Container start: load the Demo Co demo (idempotent; needs `SEED_USER_PASSWORD`) |

## Database setup (migrations only)

| Variable | Meaning |
| --- | --- |
| `DATABASE_URL` | Owner connection for `alembic upgrade head`. The running app doesn't need it |
| `DAELYS_APP_PASSWORD` | Password the first migration gives the `daelys_app` role |
| `POSTGRES_PASSWORD` | Superuser password for the local Postgres container (local only) |

## Auth and web

| Variable | Default | Meaning |
| --- | --- | --- |
| `JWT_TTL_MINUTES` | 60 | Token and session lifetime (1–1440); web sessions renew on activity after half of it |
| `LOGIN_RATE_LIMIT_PER_MINUTE` | 10 | Login attempts per client IP and per account |
| `COOKIE_SECURE` | false | Mark the session cookie `Secure` and send HSTS. **Set true** anywhere served over HTTPS |
| `FORWARDED_ALLOW_IPS` | — | Read by uvicorn. Set to the load balancer so per-IP limits see real clients (Render: `*`) |

## Models

| Variable | Default | Meaning |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | — | This server's Anthropic key, for workspaces on "This server's keys" and for the bench |
| `GEMINI_API_KEY` | — | This server's Gemini key, used the same way (with `LLM_ROUTES=gemini:<model>`) |
| `GEMINI_API_BASE` | `https://generativelanguage.googleapis.com` | Override only for a proxy |
| `ANTHROPIC_API_BASE` | `https://api.anthropic.com` | Override only for a proxy |
| `LLM_ROUTES` | `anthropic:claude-opus-5-5,anthropic:claude-sonnet-5-5` | This server's ordered fallback chain (`anthropic` or `gemini`); later entries serve on timeout, 429, 5xx or refusal. The free blueprint sets `gemini:gemini-2.5-flash` |
| `LLM_TIMEOUT_SECONDS` | 180 | Per call |
| `LLM_RATE_LIMIT_PER_MINUTE` | 20 | Per workspace, per model endpoint |
| `FREE_TIER_GEMINI_API_KEY` | — | The operator's Gemini key for the free tier. Empty: no free tier is offered |
| `FREE_TIER_MODEL` | `gemini-2.5-flash` | Model the free tier uses |
| `FREE_TIER_DAILY_CALLS_PER_WORKSPACE` | 40 | Free-tier model calls per workspace per day (UTC) |
| `FREE_TIER_DAILY_CALLS_TOTAL` | 200 | Free-tier model calls per day across all workspaces; keep it below the key's own free quota |
| `VOYAGE_API_KEY` | — | 1024-dim embeddings for vector search. Without it, search uses full-text and trigram matching and says so |
| `EMBEDDING_MODEL` | `voyage-3.5` | Must output 1024 dimensions |

## GitHub App

| Variable | Default | Meaning |
| --- | --- | --- |
| `GITHUB_WEBHOOK_SECRET` | — | Webhooks are refused (503) while empty |
| `GITHUB_APP_ID` | — | For REST backfill and PR comments |
| `GITHUB_APP_PRIVATE_KEY_PATH` | — | Path to the App's PEM. Keep it outside the repo (Render: a secret file) |
| `GITHUB_API_URL` | `https://api.github.com` | Override only for GitHub Enterprise |

## Meetings

| Variable | Default | Meaning |
| --- | --- | --- |
| `NOTIV_PATH` | — | Path to the Notiv repo; its Whisper transcription is used as a library. Empty: audio upload is 503, labelled transcripts still work |
| `NOTIV_HOST_PATH` | `./.notiv` | Host folder mounted read-only into the containers at `/notiv` (Compose) |
| `NOTIV_WHISPER_MODEL` | `small` | Read by Notiv: `tiny`, `base`, `small`, `medium` … |

## Email (`notify` action)

| Variable | Default | Meaning |
| --- | --- | --- |
| `SMTP_HOST` | — | Empty: `notify` is 503. Locally this is Mailpit; in production a relay such as `smtp-relay.brevo.com` |
| `SMTP_PORT` | 1025 | |
| `SMTP_FROM` | `daelys@localhost` | Sender address (a relay must have it verified) |
| `SMTP_USERNAME` | — | Set for a real relay: the mailer upgrades with STARTTLS, then logs in. Empty for Mailpit |
| `SMTP_PASSWORD` | — | The relay's SMTP key (Brevo: SMTP & API → SMTP keys), not an account password |

## Seed and demo

| Variable | Meaning |
| --- | --- |
| `SEED_USER_PASSWORD` | Password for every seeded demo user. Local and demo only |
| `SEED_GITHUB_INSTALLATION_ID` | Links a GitHub App installation to the Demo Co workspace |

## Local ports (Compose)

| Variable | Default | Meaning |
| --- | --- | --- |
| `PG_HOST_PORT` | 5432 | Host port for Postgres |
| `REDIS_HOST_PORT` | 6379 | Host port for Redis |
| `API_HOST_PORT` | 8000 | Host port for the API and web app |
| `MAILPIT_SMTP_HOST_PORT` | 1025 | Mailpit SMTP |
| `MAILPIT_UI_HOST_PORT` | 8025 | Mailpit inbox in the browser |

## Logging

| Variable | Default | Meaning |
| --- | --- | --- |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`. Logs never include tokens, passwords or transcripts |

## Per-workspace AI access (database, set in Settings)

Stored in `workspace_ai`, one row per workspace; no row means the default (`deployment` on a self-hosted copy,
`free` on a hosted server).

| Column | Meaning |
| --- | --- |
| `mode` | `deployment` (this server's keys), `free` (the capped free tier) or `own` (the workspace's key) |
| `provider`, `model` | For `own`: `anthropic` or `gemini`, and an optional model name |
| `key_ciphertext`, `key_hint` | The encrypted key and its last four characters; the plaintext is never stored or returned |

## Per-workspace policy (database, not environment)

Stored in the `policies` table, one row per workspace.

| Column | Default | Meaning |
| --- | --- | --- |
| `stale_pr_days` | 3 | Days without activity before a PR is stale (1–60) |
| `due_window_days` | 5 | How close a due date must be for stale-PR and CI rules (1–60) |
| `blocker_window_days` | 7 | How long a reported blocker counts (1–60) |
| `overload_limit` | 3 | Open tasks due within 7 days before an owner is overloaded (1–50) |
| `clock` | `wall` | `wall` uses real time; `event` uses the latest observed work event (replayed scenarios) |
| `auto_approve_max_tier` | 0 | Highest tier that may be auto-approved (0–2); 0 = never. Tier 3 can't be auto-approved |
| `proposal_ttl_hours` | 48 | How long a proposal stays open before it expires |
