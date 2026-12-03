# Onboarding a new team

## 1. Deploy and set up the workspace

1. **Deploy** your team's copy for free: [Deployment](DEPLOYMENT.md#deploy-your-teams-own-copy-free). Check that
   `/health` returns `{"status": "ok", ...}`.
2. **Set up.** Open the URL → **Set up Daelys**: workspace name, address (people sign in with it), your name, email
   and password. You become the owner, and setup closes for everyone else.
3. **Invite people.** Settings → Team → choose a role (lead, member or viewer) and, optionally, the person's email
   so only they can use the link → **Create invite link** → send it. Links work once and expire after 7 days. Make
   people project leads with `POST /projects/{id}/leads`.
4. **Choose AI access.** Settings → AI access: your own Gemini or Anthropic key (encrypted; only the last four
   characters are shown again), this server's keys, or the free tier if the server offers one.
5. **Someone forgot their password?** There's no email on free hosting. Remove them in Settings → Team and send a
   new invite to the same email: they choose a new password and keep their history.
6. **Point-in-time restore:** Neon console → Branches → *Restore* to a timestamp, into a new branch first; point a
   staging deploy at it, verify, then switch.

## 2. GitHub App: permissions and why

| Permission | Why |
| --- | --- |
| Issues: read & write | read issues for work items; write only to post approved comments |
| Pull requests: read & write | read PRs, links and status; post approved `comment_on_pr` |
| Checks: read | CI status for the `ci_failing_near_due` rule |
| Metadata: read | required by GitHub |

Webhook events: `pull_request`, `issues`, `issue_comment`, `check_run`. Webhook URL:
`https://<api>/webhooks/github`, secret = `GITHUB_WEBHOOK_SECRET`. Install the app on the team's repos and link the
installation id to the workspace (integrations table, or `SEED_GITHUB_INSTALLATION_ID` for the demo).

## 3. First backfill

As a lead: `POST /connectors/github/backfill`. It pulls issues and PRs (resuming from a cursor), the worker projects
them and evaluates risk. Then accept a plan from the team's brief so tasks have lanes, owners and due dates.

## 4. Speaker mapping (meetings)

Upload transcripts with `Name: text` lines. Daelys maps a speaker to a member by an explicit mapping first, else by a
unique first-name match. Unmapped speakers appear on the meeting page; a lead maps them once (`PUT /speakers`).
Audio recordings are transcribed by Notiv without speakers; prefer labelled transcripts when owners matter.

## 5. Approval tiers

| Tier | Actions | Approval |
| --- | --- | --- |
| 2 workspace | reassign, move_due, split, create_item | owner or lead of the item's project; can be undone |
| 3 external | notify (email), comment_on_pr | owner or project lead; never auto-approved; not undoable |

Owners make leads project leads (`POST /projects/{id}/leads`). `policies.auto_approve_max_tier` can allow tier-2
auto-approval (default 0 = off); tier 3 can never be auto-approved. Proposals expire after 48 h.

## 6. Verify isolation before go-live

Run `docs/process/verification/SPRINT_1_CHECKS.md` checks 1–6 against the deployed database and API: app role is not superuser
and has no BYPASSRLS; every table has RLS; another workspace's ids return 404; no tenant set returns zero rows. Then
`make bench SUITE=safety` against staging.
