# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Daelys has not had a tagged release;
sections are dated by milestone.

## Deploy preparation — 2026-12-11

### Added
- Real email for the `notify` action: `SMTP_USERNAME` and `SMTP_PASSWORD` switch the mailer to STARTTLS plus login,
  so a free relay such as Brevo works (port 2525 on Render's free plan); 3 tests (PB-10).

### Changed
- The demo company is now Demo Co, with a neutral team (Jerry Lane, owner).
- Dependabot is removed; dependency updates are applied by hand.
- Deployment guide: Neon's connection pooling must be off, because live updates use `LISTEN/NOTIFY`.

### Fixed
- First deploy to Neon stopped at migration 0001 ("permission denied to alter role"): Neon's owner isn't a
  superuser. The app role is now only tightened when it actually has extra rights; verified on a Neon-like
  non-superuser owner and on a superuser.

## Pre-deployment audit fixes — 2026-12-05

### Added
- `DEMO_PUBLIC`: visitors enter the demo in one click; the demo's team and AI settings are fixed for everyone.
- Play week 2 and Reset to week 1 for the demo; a "Get started" checklist for new workspaces; a not-found page.
- `GET /auth/session` (null when signed out), `POST /auth/demo`, `POST /admin/play-week-2`; 10 regression tests.

### Changed
- Invite look-up is `POST /auth/invites/lookup`, so tokens never appear in URLs or logs.
- Web sessions renew on activity; responses are gzipped; the landing screenshot is a 214 KB JPEG.
- Evidence opens the in-app event page; the external link is hidden in the demo.
- The time machine form is no longer shown in workspaces (the API stays).

### Fixed
- Plain-language message when no AI key is set; lanes no longer collapse around 1024 px; on phones the task
  panel scrolls into view; viewers aren't offered a comment box; the scenario clock updates live; upper-case
  workspace names sign in.

## Self-serve teams — 2026-11-26

### Added
- First-run setup for a team's own copy, signup for a hosted server, single-use invite links with roles, and member
  management (change role, remove, re-invite to reset a password).
- Per-workspace AI access: the workspace's own Gemini or Anthropic key (encrypted), the server's keys, or a free
  tier on the operator's Gemini key with daily caps per workspace and in total.
- A Gemini provider alongside Anthropic, and a Gemini bench config (`make bench CONFIGS=gemini-2.5-flash`).
- Free hosting: the job worker can run inside the API process, migrations can run at start, and `render.yaml` is
  now a free single-service blueprint with a Deploy button in the README.
- Settings page for owners; 21 new tests (180 in total).

### Changed
- The paid two-service blueprint moved to `render.standard.yaml`.
- Public buttons follow what the server offers (setup, demo, signup or sign in) instead of always opening the demo.
- Scope change CR-07: signup is no longer cut; billing, email and a marketing funnel still are.

## [Unreleased] — 2026-11-24

### Added
- Project-management documentation in `docs/project-management/`: charter, PRD, roadmap, milestones, product
  backlog, risk register, QA report and closure report, all sharing one set of requirement, milestone, backlog, risk
  and defect IDs.
- Runbook entry for host-port clashes with other local projects.
- Documentation set: product overview, one-page case study, evaluation, results and testing, development history,
  API reference, configuration reference, runbook, design system, this changelog and a docs index.
- A `--watch` colour token used by health dots, board stripes and graph nodes.

### Changed
- Redesigned the journey from landing page to workspace around one AI-generated collage
  (`web/img/collage.webp`) and one cobalt blue. Warm stone paper replaced the sage palette; "for review" is lilac,
  "approved" is leaf green.
- The case study is now a one-page product case study. Its engineering detail moved to Architecture and Results and
  testing.
- `docs/SPRINT_STATUS.md` and the development history were folded into Milestones; results and testing became the
  QA report.

### Fixed
- `.webp` files are served as `image/webp`; with `nosniff`, browsers could refuse them before.
- The hero photo card no longer shows content from the source image beyond its crop.

### Removed
- Dark mode. Every screen now uses the light stone paper of the landing page (`color-scheme: only light`).
- An earlier third-party reference image whose licence was unclear, and every crop of it.
- The image slivers beside the principles band.

## Pre-push audit — 2026-11-19

### Security
- One streaming reader caps every upload while reading, so a chunked body can't exhaust memory.
- `Referrer-Policy` on every response; HSTS when `COOKIE_SECURE`; a client's `X-Request-ID` is kept only if it is a
  plain token of up to 64 characters.
- The running app no longer requires the owner database URL.

### Fixed
- Losing the `LISTEN` connection now ends open SSE streams after one refetch, so browsers reconnect and listening
  resumes.

### Changed
- Compose restarts infrastructure services; the Notiv mount defaults to an ignored `./.notiv`.
- Process documents moved under `docs/process/`; bench run logs are git-ignored.

## Sprint 5: meetings, summaries, search, ship — 2026-11-08/09

### Added
- Meetings from labelled transcripts and Notiv audio, with cited extraction, matching and `create_item` proposals.
- Weekly summaries, Ask Daelys, duplicate suggestions, comments, `.ics` upload, demo reset.
- Meetings, duplicates, faithfulness and ops bench suites.
- Production image, `render.yaml`, deployment and onboarding guides; the first full web UI.

### Fixed
- The event clock follows observed work only (a meeting dated "today" had produced a 239-day slip).
- Effects no longer return values React treats as cleanups (blank screen after sign-in navigation).
- One shared `EventSource` per tab (two streams per page hit the browser's connection limit).
- Weekly summary dates use local formatting; the server normalises to Monday UTC.

## Sprint 4: proposals, approvals, execution, audit — 2026-11-07

### Added
- LangGraph proposer with read-only tools and five typed actions.
- Approval tiers, project leads, expiry and `min(agent, approver)` permission.
- The executor: exactly once, audited, undo for tier 2, crash recovery for tier 3.
- Safety suite (11 cases) as a CI gate.

## Sprint 3: the risk loop — 2026-11-07

### Added
- Five SQL risk rules, slip propagation, the noisy-OR score and health roll-up.
- The why panel, explanations behind the citation checker, the time machine, live updates over SSE.
- Risk bench suite.

## Sprint 2: plan from brief — 2026-11-07

### Added
- LLM gateway with ordered fallback and `agent_runs` logging.
- Planner, validators and one repair retry; plan acceptance writes events.
- DaelysBench harness and plan suite; the web shell with cookie sessions, CSRF and a strict CSP.

## Sprint 1: foundation — 2026-11-04/05

### Added
- Schema with row-level security on every table and the restricted `daelys_app` role.
- Idempotent, ordered event appends and the order-independent projector.
- Scenario replay and GitHub connectors; the Demo Co scenario.
