# Pre-deployment audit

| | |
| --- | --- |
| **Date** | 2026-12-04 (audit) and 2026-12-05 (fixes and final pass) |
| **Build audited** | `8ac211b` on `main` (pushed; CI green) |
| **How** | Live API probing of all 65 routes as every role, signed out and from another workspace; a browser walkthrough of every screen at 375, 1024, 1280 and 1440 px; a rehearsal of the free Render deploy on a brand-new database with the production image; code and configuration review |
| **Verdict before fixes** | **NOT READY** for a public demo (C-1, C-2); ready with warnings for a team's private copy |
| **Verdict after fixes** | **READY WITH WARNINGS** ([section 8](#8-final-verdict)) |

Severity: **Critical** blocks deployment; **Major** a user will hit it or it weakens security; **Minor** polish or a
small risk. Every issue below was reproduced; "Status" records what happened to it.

## 1. Critical blockers

| ID | Issue | Where | Steps to reproduce | Expected | Actual | Fix | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| C-1 | A visitor to the public demo can't get in | `web/js/pages/login.js` sign-in card; no public demo entry | Open the deployed URL → Open the demo | One click into the demo | The card asks for a password that "comes from whoever runs this server"; nothing shows it | `DEMO_PUBLIC=true` enables `POST /auth/demo`, which signs the visitor into the demo workspace; "Open the demo" uses it | Fixed |
| C-2 | Anyone in the demo can change its team and AI settings for everyone | `api/routes/workspace.py` (invites, members, AI settings) | As the demo owner, Settings → Team → remove members, or AI access → save a bogus key | A shared demo can't be broken by a visitor | Members could be removed and invites created; a bogus key broke AI for every visitor. Demo reset doesn't restore either | Team and AI-settings changes are refused in demo workspaces with a clear message; Settings shows them read-only | Fixed |

## 2. Major bugs

| ID | Issue | Where | Steps to reproduce | Expected | Actual | Fix | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| M-1 | Invite tokens are written to access logs | `GET /auth/invites/{slug}/{token}` | Open an invite link; read the API log (or Render's request log) | Tokens never logged | The full token is in the logged URL path | Look-up moved to `POST /auth/invites/lookup` with the token in the body | Fixed |
| M-2 | Demo evidence links open a 404 on a stranger's GitHub account | Why panel evidence links (`web/js/pages/why.js`) | Demo → at-risk task → click "[424] ci.completed" | Evidence opens | `github.com/tiffin-box/tiffin-box-app/pull/21` is a 404; the `tiffin-box` account belongs to someone else | Evidence opens Daelys's own event page; the external link is shown there only for non-demo workspaces | Fixed |
| M-3 | Everyone is signed out 60 minutes after signing in, even while working | `api/routes/auth.py` cookie; no renewal | Sign in; keep working for an hour | Active users stay signed in | 401 and back to sign-in at exactly 60 minutes | The session cookie is renewed on requests once it is past half its lifetime | Fixed |
| M-4 | Users see server jargon when AI isn't set up | `core/llm.py` / `core/ai_access.py` message | Without a key, click Propose fixes or Write summary | "No AI key yet; an owner can add one in Settings → AI access" | "This needs setting up first: ANTHROPIC_API_KEY is not set" | Plain-language message that names the next step | Fixed |
| M-5 | On a phone, tapping a task seems to do nothing | Project board, `web/js/pages/project.js` | 375 px wide → tap any task | The task's details appear | The why panel renders 1,600 px below, under all lanes | The panel scrolls into view when opened on narrow screens | Fixed |
| M-6 | At ~1024 px the lanes collapse to ~50 px when a task is open | `web/styles.css` board grid | 1024 px wide → open a task | Readable lanes | Words wrap one per line; lane titles cut off ("Engineeri") | The why panel moves below the lanes up to 1200 px wide | Fixed |
| M-7 | A new team gets no guidance, plus a demo-only tool | Projects page, `web/js/pages/projects.js` | Fresh deploy → set up → land on Projects | Clear first steps | An empty page and a "Time machine" prefilled with `tiffin_box`, `week1,week2`, `600` | A "Get started" checklist for new workspaces; the time machine shows only in demo workspaces | Fixed |
| M-8 | The README says the board works without a key, but a new board has no way to get tasks without one | README, deployment guide | Fresh deploy, no key, no GitHub App → try to add a task | Tasks can be added, or the docs say what's needed | Tasks come only from a plan (needs a model) or GitHub (needs an App) | Docs corrected; a manual "add task" is backlog item PB-16 | Fixed (docs); feature tracked |

## 3. Minor bugs and UI/UX issues

| ID | Issue | Where | Steps | Actual → fix | Status |
| --- | --- | --- | --- | --- | --- |
| m-1 | Viewers are offered a comment box that fails with "insufficient role" | Why panel | Sign in as a viewer → open a task → Post | Box hidden for viewers; 403s read "You don't have permission to do that" | Fixed |
| m-2 | The "Scenario time" clock doesn't move after a live update | Top bar | Replay week 2 with the board open | Clock stays at the old time → refreshed on live updates | Fixed |
| m-3 | Every signed-out page logs a red 401 in the console | `GET /auth/me` on load | Open the landing page with dev tools | 401 error → `GET /auth/session` answers 200 with `null` when signed out | Fixed |
| m-4 | Unknown addresses silently show the home page | Routing, `web/js/app.js` | Open `#/no-such-page` | Home with the wrong URL → a "Page not found" screen | Fixed |
| m-5 | Nothing is compressed | API static files and JSON | Request any `.js` with `Accept-Encoding: gzip` | 131 KB raw → gzip for responses over 1 KB (live-update streams excluded) | Fixed |
| m-6 | The landing screenshot is 492 KB | `web/img/board.png` | Load the landing page | → re-encoded as JPEG | Fixed |
| m-7 | API sign-in fails with an upper-case workspace name | `POST /auth/login` | `"tenant": "TIFFIN-BOX"` | 401 → workspace names are lower-cased | Fixed |
| m-8 | Signing out doesn't invalidate an already-copied token | Stateless JWT | Copy the cookie, sign out, reuse it | Works until it expires → accepted risk, documented | Accepted |
| m-9 | `/docs` and `/openapi.json` are public | FastAPI defaults | Open `/docs` | Public API description → accepted: useful to self-hosters, reveals no data | Accepted |
| m-10 | People can't change their own password; projects can't be renamed or deleted | Product gaps | — | → backlog PB-17, PB-18 | Tracked |

## 4. Security and production risks

| Check | Result |
| --- | --- |
| Signed-out access | All 56 non-public routes answer 401 (verified live) |
| Role checks | Owner-only and lead-only routes refuse lower roles with 403 (verified live for 7 owner-only routes × 3 roles) |
| Cross-workspace access | Another workspace's IDs return 404 or empty lists on every read; writes refused (verified live) |
| CSRF | Cookie-authenticated write without the header → 403 (verified) |
| Cookie | `HttpOnly`, `SameSite=Strict`; `Secure` when `COOKIE_SECURE=true` |
| Headers | CSP, `nosniff`, `Referrer-Policy`, request IDs on every response; unsafe request IDs aren't echoed |
| Injection | HTML in a comment renders as text (verified in the browser); SQL uses bound parameters only |
| Bad input | No route returned a 500 for empty, wrong-type or non-JSON bodies, as any role (verified for every write route) |
| Secrets | None in tracked files or history; `.env` excluded from git and from the Docker image |
| Dependencies | `pip-audit --strict`: no known vulnerabilities |
| Free deploy | Rehearsed with the production image on an empty database: migrations at start, owner URL removed from the process, worker runs inside the API, setup works once |
| Personal data | The commit author email is a personal address and is public in the repository history (information only; rewriting history isn't recommended) |

## 5. Unnecessary or unfinished elements

- The time machine form exposes developer inputs (scenario name, timelines, speed): now demo-only (M-7).
- No manual task creation, password change, or project rename/delete (PB-16 to PB-18).
- The local development database holds leftover test workspaces (`bench-*`, `*-replay-*`); production databases start empty, so this doesn't ship.

## 6. Features and flows tested and working

- **Public pages:** landing navigation and section scrolling; image loading; sign-in with a wrong password (clear message), help screens.
- **Onboarding:** all three steps, Skip, "Enter the workspace".
- **Home:** greeting, health, project cards, demo reset, sign-out (returns to the landing page; a signed-out deep link goes to sign-in).
- **Board:** lanes, risk tags, the why panel, signals with evidence, event page, comments (posting, plain-text rendering), dependency graph.
- **Live updates:** replaying week 2 with the board open flipped it to "At risk" (3 tasks) without a reload.
- **Meetings:** transcript upload, line parsing, automatic speaker matching by first name, meeting page.
- **Other pages:** Proposals, Ask, Audit log (filters render) and Settings (AI access, team, invite → join flow) all load for the right roles. A viewer doesn't see Audit log or Settings.
- **Layouts:** mobile (375 px) board with no sideways scrolling, menu drawer opens and closes, Settings; desktop at 1280 and 1440 px.
- **Free deployment path end to end:** first-run setup (201), a second setup refused (409), in-process worker replaying 30 events.
- **Checks:** test suite 179 passed, 1 skipped; lint, types and dependency audit clean; CI green.

**Re-verified after the fixes (2026-12-05):**
- **Public demo:** one click on "Open the demo" goes straight in, with no password and a clean console.
- **Demo controls:** Reset → On track (Mar 6). Play week 2 → 3 tasks at risk within a minute, and the scenario clock
  moves to Mar 13 live.
- **Evidence:** links open the in-app event page, with no external link in the demo. Messages without a key name
  Settings → AI access.
- **Demo Settings:** read-only (notice shown, no invite form, no Save or Remove, role menus disabled).
- **Layouts:** at 1024 px the lanes are 219 px wide and the panel opens below them, in view. On a phone, tapping a
  task brings its panel into view.
- **Roles:** viewers see no comment box.
- **New workspace:** shows "Get started", with no time machine.
- **Unknown addresses:** show "Page not found".
- **Server:** static files are gzipped. Invite tokens don't appear in logs. Upper-case workspace names sign in.
- **Live API audit:** re-run across all 68 routes with no anomalies.

## 7. Could not be verified, and why

| Area | Why |
| --- | --- |
| Every AI feature with a real model (plans, explanations, proposals, extraction, summaries, Ask) | No model key on this machine; the error paths were verified |
| Gemini on the live API | No Gemini key; tested against a stand-in |
| A real Render and Neon deployment | No accounts; rehearsed locally with the production image |
| GitHub App webhooks, backfill and PR comments | No GitHub App |
| Email `notify` through a real relay | Mailer has no TLS/auth; Mailpit only |
| Audio meetings | Needs Notiv and its audio stack, which the production image leaves out |
| Screen readers | Not run; keyboard focus and contrast were checked earlier ([Design system](../DESIGN_SYSTEM.md#7-accessibility)) |
| Load beyond a single user | Not run; latency of the main reads is 20–150 ms warm, the time machine ~0.45 s |

## 8. Final verdict

**READY WITH WARNINGS.**

All 2 critical and 8 major issues are fixed and re-verified (M-8 by correcting the docs; the missing feature is
PB-16), and so are 7 of the 10 minor ones. Of the other three, two are accepted risks and one is tracked. 10
regression tests cover the fixes.

| Check | Result (2026-12-05) |
| --- | --- |
| Tests | 190: 189 passed, 1 skipped (needs macOS speech tools); 83% coverage |
| Lint, types | `ruff` and `ruff format --check` clean; `mypy` clean across 98 source files |
| Dependencies | `pip-audit --strict`: no known vulnerabilities |
| Live API audit | 68 routes: no unauthenticated access, no 500s, no cross-workspace leaks, role checks hold |
| Free deploy rehearsal | Production image on an empty database: migrations, worker, first-run setup all work |

**Warnings, in order of importance:**
1. **No AI feature has run against a live model,** and Gemini is tested only against a stand-in. Run
   `make bench CONFIGS=gemini-2.5-flash` with a free key before telling anyone the AI works (PB-01).
2. **The real Render and Neon deploy is unproven.** The rehearsal used the same image locally. Two things only a
   real Neon project can confirm:
   - Neon's owner role can create the `daelys_app` role and the `vector` and `pg_trgm` extensions.
   - The `?ssl=require` connection works.
3. **The public demo is shared.** Every visitor is the same demo owner, so one visitor's Reset or Play affects
   everyone watching. That's acceptable for a portfolio demo, not for anything private.
4. **Signing out doesn't revoke a copied token;** it stays valid until it expires (up to 60 minutes, renewed while
   in use). Accepted for now.
5. **A new team without AI access or a GitHub App can't put tasks on its board** (PB-16).
6. **GitHub App, real email and audio meetings** remain unverified end to end.
