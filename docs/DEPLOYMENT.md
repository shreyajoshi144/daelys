# Deployment

**Status (2026-11-26): ready to deploy for free, not deployed yet.** The free blueprint ([`render.yaml`](../render.yaml))
and the README's Deploy button are in place, and the production image is verified locally. Deploying is tracked as
PB-03 in the [product backlog](project-management/PRODUCT_BACKLOG.md#4-open-backlog).

## Two ways to run Daelys

| | A team's own copy (`DAELYS_MODE=self_hosted`) | One server for many teams (`DAELYS_MODE=hosted`) |
| --- | --- | --- |
| How a team starts | The first visitor creates the only workspace at `/#/setup`, then invites the team | Anyone creates a workspace at `/#/signup` |
| AI access offered | This server's keys, a workspace's own key, the free tier if configured | A workspace's own key, the free tier if configured (never this server's keys) |
| Who pays for AI | The team, through its own keys | Each workspace with its own key; the operator for the capped free tier |

Both run from the same image. A free deployment costs nothing as long as no card is attached to Render, Neon or the
Gemini key; past their free limits they refuse or pause rather than bill.

## Deploy your team's own copy (free)

About 30 minutes. You need a GitHub, Render and Neon account (all free).

1. **Neon (10 min).**
   1. Create a Postgres 16 project.
   2. In **Connect**, turn **Connection pooling off** (the host must not contain `-pooler`): live updates use
      `LISTEN/NOTIFY`, which Neon's pooler doesn't support. Copy the owner connection string and change `postgresql://` to `postgresql+asyncpg://`. Keep `?ssl=require`
      (drop other query parameters such as `channel_binding`).
   3. Pick a strong `DAELYS_APP_PASSWORD`. Derive the second URL from the first:
      - `DATABASE_URL=postgresql+asyncpg://<owner>:<pw>@<host>/<db>?ssl=require` (migrations only)
      - `APP_DATABASE_URL=postgresql+asyncpg://daelys_app:<DAELYS_APP_PASSWORD>@<host>/<db>?ssl=require`
2. **Render (10 min).** Click **Deploy to Render** in the README (or New → Blueprint → this repository).
   1. Fill the values Render asks for: the two URLs and `DAELYS_APP_PASSWORD`. Leave the optional keys empty if
      you don't have them yet.
   2. Render generates `JWT_SECRET` and `DAELYS_SECRETS_KEY` and creates a free Key Value instance for Redis.
   3. The first start runs the migrations (`MIGRATE_ON_START`), which create the `vector` and `pg_trgm`
      extensions and the `daelys_app` role, then starts the API with the job worker inside it
      (`RUN_WORKER_IN_API`).
3. **Set up (5 min).** Open the service's URL → **Set up Daelys** → create your workspace. You're its owner.
4. **Invite your team.** Settings → Team → Create invite link, one per person. Each link works once, for 7 days.
5. **AI access.** Settings → AI access. Paste your own Gemini or Anthropic key, or set `GEMINI_API_KEY` on the
   Render service and choose "This server's keys". A free Gemini key works for a small team.

**Good to know about free hosting:**
- The service sleeps after about 15 minutes without visitors; the next visit waits about a minute while it wakes.
  Scheduled jobs (the risk re-check every 10 minutes) also pause while it sleeps and catch up when it wakes.
- Render's free Postgres expires, which is why the database is Neon.
- Free-plan limits change; check Render's and Neon's current plans when you sign up.

## Run a public server for many teams (the operator's view)

Same steps, with these values on the Render service:

| Variable | Value | Why |
| --- | --- | --- |
| `DAELYS_MODE` | `hosted` | Opens `/#/signup` and hides "This server's keys" from workspaces |
| `FREE_TIER_GEMINI_API_KEY` | your Gemini key | Offers the free tier. Create it without billing, so Google refuses rather than charges past its quota |
| `FREE_TIER_DAILY_CALLS_TOTAL` | below your key's daily free quota | The hard ceiling across all workspaces |
| `FREE_TIER_DAILY_CALLS_PER_WORKSPACE` | e.g. 40 | Keeps one workspace from using everyone's calls |
| `SEED_DEMO_ON_START`, `SEED_USER_PASSWORD` | `true`, a demo password | Loads the Demo Co demo |
| `DEMO_PUBLIC` | `true` | Visitors enter the demo in one click as its owner, with no password. Its team and AI settings can't be changed, and Reset puts the scenario back |

Signup is limited to `SIGNUP_RATE_LIMIT_PER_HOUR` per address (default 5). Workspaces on the free tier see a
plain-language notice that Google's free tier may use requests to improve its products.

## What works without any keys

| Feature | Without keys | Needs |
| --- | --- | --- |
| Setup, signup, invites, members, settings | ✅ | — |
| Board, risk, why panel, demo play and reset, audit, comments | ✅ once tasks exist | Tasks come from a plan (needs AI access) or GitHub (needs an App); adding tasks by hand is PB-16 |
| Labelled-transcript meetings (upload, speakers) | ✅ | — |
| Planning, explanations, proposals, meeting extraction, summaries, Ask | `503 not_configured`, or a clear daily-limit message on the free tier | Any of the three AI access options |
| Vector search | Lexical search instead (and says so) | `VOYAGE_API_KEY` |
| GitHub webhooks, backfill, PR comments | `not_configured` | A GitHub App ([Onboarding](ONBOARDING.md#2-github-app-permissions-and-why)) |
| Email `notify` | `not_configured` | An SMTP relay, e.g. Brevo's free plan: `SMTP_HOST=smtp-relay.brevo.com`, `SMTP_PORT=2525`, `SMTP_USERNAME`, `SMTP_PASSWORD` (an SMTP key) and a verified `SMTP_FROM` |
| Audio meetings (Notiv/Whisper) | `not_configured` | Local only: the image leaves out the 1.5 GB audio stack |

## A paid layout

[`render.standard.yaml`](../render.standard.yaml) runs the API and the worker as separate services, with migrations
as a pre-deploy step instead of at start. Use it from the Render dashboard (New → Blueprint, choosing that file)
once a team outgrows the free plan. Copy the API's secret values into the `daelys-shared` environment group for the
worker, including `JWT_SECRET`; leave `DATABASE_URL` on the API only.

## Production checks after deploying

From [`docs/process/verification/SPRINT_5_CHECKS.md`](process/verification/SPRINT_5_CHECKS.md) 9–16:
- `/health` returns ok; cold-start time noted
- isolation checks 1–6 of `SPRINT_1_CHECKS.md` against the real database
- log search for secrets
- 30 rapid logins (rate limit) and 6 rapid signups on a hosted server
- `hey -z 2m -c 20` on read endpoints: record p95 and errors
- a restart during a replay
- the stranger test: someone who has never seen Daelys sets up a workspace and invites a teammate without help

## Fixed while preparing this

- **Dockerfile defaults.** Production-safe by default (no dev tools, no audio stack); `docker-compose.yml` opts in
  locally.
- **Port.** The start command listens on `$PORT`, defaulting to 8000.
- **Rate limiting behind a proxy.** `FORWARDED_ALLOW_IPS` is set so per-IP limits see real clients behind
  Render's load balancer.
- **Owner credentials.** The running app never holds the owner `DATABASE_URL`: with `MIGRATE_ON_START` it is
  removed from the environment right after migrations.
- **HTTPS headers.** With `COOKIE_SECURE=true`, responses send `Strict-Transport-Security`; all send
  `Referrer-Policy`.
- **Uploads.** Brief, audio, `.ics` and webhook bodies are read with a hard cap while streaming.
- **Resilience.** Live updates recover after a database restart; Compose restarts its services.

## Rollback and recovery

- **Code:** Render → service → Deploys → roll back. Migrations are additive (0001–0007), so the previous code still
  runs against the newer schema.
- **Data:** Neon → Branches → restore to a timestamp, into a new branch first; point a staging deploy at it, verify,
  then switch ([Onboarding](ONBOARDING.md)).
- **Encryption key:** keep `DAELYS_SECRETS_KEY` when redeploying. If it changes, saved workspace keys can't be
  decrypted and owners must paste them again (the app says so).
