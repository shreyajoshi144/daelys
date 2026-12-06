import { api } from "../api.js";
import { Icon } from "../icons.js";
import { confirmDialog, Crop, Empty, toast } from "../ui.js";
import { ErrorNote, HealthCard, html, navigate, useLiveUpdates, useLoad, useState } from "../lib.js";

export function ProjectsPage({ canEdit, isOwner, isDemo, me }) {
  const { data: projects, error, reload } = useLoad(() => api.projects(), []);
  const health = useLoad(() => api.health(), []);
  useLiveUpdates(health.reload);
  const [name, setName] = useState("");
  const [createError, setCreateError] = useState(null);

  async function create(e) {
    e.preventDefault();
    try {
      const project = await api.createProject(name.trim());
      setName("");
      navigate(`/projects/${project.id}`);
    } catch (err) {
      setCreateError(err);
      reload();
    }
  }

  const firstName = (me.display_name || "").split(" ")[0];
  return html`
    <div class="page-head">
      <div><h1>${greeting()}${firstName ? `, ${firstName}` : ""}</h1>
        <p>Every launch in ${me.tenant_name}, with health computed from what actually happened.</p></div>
    </div>
    ${health.data && html`<${HealthCard} title="Workspace health" health=${health.data.health}
      detail=${`${health.data.counts.at_risk} at risk · ${health.data.counts.watch} to watch`} />`}
    <${ErrorNote} error=${error} />
    <h2>Projects</h2>
    <div class="cards">
      ${(projects || []).map((p, i) => {
        const h = health.data && health.data.projects.find((x) => x.project_id === p.id);
        return html`<a key=${p.id} class="card project-card" href=${`#/projects/${p.id}`}>
          <span class="band" aria-hidden="true"><${Crop} name=${BANDS[i % BANDS.length]} /></span>
          <span class="name">${p.name}</span>
          ${h && html`<span class="status"><span class=${`dot ${HEALTH_CLASS[h.health] || "ok"}`}></span>${h.health}</span>`}
          <span class="foot">Created ${new Date(p.created_at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}
            <span class="spacer"></span><${Icon} name="arrow" small /></span>
        </a>`;
      })}
      ${canEdit && html`
        <form class="card new-card" onSubmit=${create}>
          <span class="status"><${Icon} name="plus" small />New project</span>
          <input value=${name} onInput=${(e) => setName(e.target.value)} placeholder="Project name" maxlength="200" required aria-label="New project name" />
          <button type="submit">Create project</button>
          <${ErrorNote} error=${createError} />
        </form>`}
    </div>
    ${projects && projects.length === 0 && !canEdit && html`<${Empty} title="No projects yet">A lead or owner can create the first one.<//>`}
    ${projects && projects.length === 0 && canEdit && !isDemo && html`<${GettingStarted} isOwner=${isOwner} />`}
    ${isOwner && isDemo && html`
      <h2>Demo scenario</h2>
      <div class="tools"><${ResetDemo} onDone=${health.reload} /></div>`}
  `;
}

const HEALTH_CLASS = { "At risk": "at_risk", Watch: "watch", "On track": "ok" };
const BANDS = ["water", "blossom", "leafshadow", "clouds", "leaf"];

function greeting() {
  const hour = new Date().getHours();
  return hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
}

// What a brand-new team does first. Shown until the workspace has a project.
function GettingStarted({ isOwner }) {
  return html`<section class="card getting-started" aria-labelledby="gs-title">
    <h3 id="gs-title">Get started</h3>
    <ol>
      <li>${isOwner ? html`<a href="#/settings">Choose AI access</a>` : "Ask your owner to choose AI access"}: your own Gemini or
        Anthropic key, or the free tier if this server offers one. Plans, explanations and proposals need it.</li>
      <li>Create a project with the form above.</li>
      <li>In the project, paste your launch brief and generate a plan. Every task links back to the brief.</li>
      <li>${isOwner ? html`<a href="#/settings">Invite your team</a>` : "Ask your owner to invite the team"} with single-use links.</li>
      <li>Optional: connect GitHub so pull requests and CI runs feed the risk rules (see the onboarding guide).</li>
    </ol>
  </section>`;
}

// The demo's two moves: play week 2 to watch the launch slip, and reset to week 1 to start again.
function ResetDemo({ onDone }) {
  const [state, setState] = useState(null);
  async function reset() {
    const ok = await confirmDialog({
      title: "Reset the demo?",
      body: "The workspace goes back to the end of week 1. Proposals, meetings and comments are cleared; people and projects stay.",
      confirmLabel: "Reset scenario",
    });
    if (!ok) return;
    try {
      const res = await api.resetScenario();
      setState({ message: `Back to the end of week 1 (${res.replayed_events} events). Play week 2 to watch the risk appear.` });
      toast("Demo reset to week 1");
      onDone();
    } catch (err) {
      setState(err);
    }
  }
  async function play() {
    try {
      await api.playWeek2();
      setState({ message: "Week 2 is playing. Open the project: tasks turn at risk as CI fails and blockers come up, over about a minute." });
      toast("Week 2 is playing");
    } catch (err) {
      setState(err);
    }
  }
  return html`<section class="card">
    <h3><${Icon} name="pulse" small /> Demo scenario</h3>
    <p class="muted small">A meal-subscription launch over two weeks. Week 1 is on track; in week 2, checkout's CI
      starts failing and a blocker comes up in standup.</p>
    <div class="row"><button class="primary" onClick=${play}>Play week 2</button><button onClick=${reset}>Reset to week 1</button></div>
    ${state && html`<p class=${state.status ? "error" : "muted small"}>${state.message}</p>`}</section>`;
}
