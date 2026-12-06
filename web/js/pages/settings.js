// Workspace settings for owners: how the workspace reaches an AI model, and who is on the team.
import { api } from "../api.js";
import { Icon } from "../icons.js";
import { ErrorNote, html, useLoad, useState } from "../lib.js";
import { confirmDialog, Loading, toast } from "../ui.js";

const MODE_TEXT = {
  free: {
    title: "Free tier",
    body: "Uses this server's shared Gemini key, with a daily limit per workspace. Good for trying Daelys. Google's free tier may use what's sent to improve its products, so don't use it for confidential work.",
  },
  own: {
    title: "Your own API key",
    body: "Your workspace's own Gemini or Anthropic key, stored encrypted. No daily limit from this server; your provider bills you directly.",
  },
  deployment: {
    title: "This server's keys",
    body: "The keys set when this copy of Daelys was deployed. Use this on your own team's server.",
  },
};

function AiAccess({ locked }) {
  const { data, error, reload } = useLoad(() => api.aiSettings(), []);
  const [draft, setDraft] = useState(null);
  const [saveError, setSaveError] = useState(null);
  const [busy, setBusy] = useState(false);
  if (error) return html`<${ErrorNote} error=${error} />`;
  if (!data) return html`<${Loading} label="Loading AI settings" />`;

  const form = draft || { mode: data.mode, provider: data.provider || "gemini", model: data.model || "", api_key: "" };
  const set = (patch) => setDraft({ ...form, ...patch });
  const keepsKey = data.mode === "own" && data.provider === form.provider && data.key_hint;

  async function save(e) {
    e.preventDefault();
    setBusy(true);
    setSaveError(null);
    try {
      const body = { mode: form.mode };
      if (form.mode === "own") {
        body.provider = form.provider;
        if (form.model.trim()) body.model = form.model.trim();
        if (form.api_key.trim()) body.api_key = form.api_key.trim();
      }
      await api.saveAiSettings(body);
      setDraft(null);
      reload();
      toast("AI access saved");
    } catch (err) {
      setSaveError(err);
    } finally {
      setBusy(false);
    }
  }

  const usage = data.free_tier;
  return html`<section class="card settings-card" aria-labelledby="ai-title">
    <h3 id="ai-title"><${Icon} name="settings" small /> AI access</h3>
    <p class="muted small">Planning, explanations, proposals, meeting extraction, summaries and Ask use a model.
      Everything else works without one.</p>
    <form onSubmit=${save}>
      <fieldset disabled=${locked} class="plain-fieldset">
      <div class="choices" role="radiogroup" aria-label="How this workspace reaches a model">
        ${data.available_modes.map((mode) => html`<label key=${mode} class=${`choice${form.mode === mode ? " on" : ""}`}>
          <input type="radio" name="mode" value=${mode} checked=${form.mode === mode} onChange=${() => set({ mode })} />
          <span><b>${MODE_TEXT[mode].title}</b><span class="muted small">${MODE_TEXT[mode].body}</span></span></label>`)}
      </div>
      ${data.available_modes.length === 0 && html`<p class="notice">This server has no AI access set up. Its operator can
        set a free-tier key, the encryption key for workspace keys, or its own keys.</p>`}
      ${form.mode === "free" && usage && html`<div class="meter" aria-label="Free tier use today">
        <div class="meter-bar"><span style=${{ width: `${Math.min(100, (usage.used_today / usage.limit_per_workspace) * 100)}%` }}></span></div>
        <span class="small">${usage.used_today} of ${usage.limit_per_workspace} free AI calls used today · resets at midnight UTC</span></div>`}
      ${form.mode === "own" && html`<div class="own-key">
        <label class="inline-label small">Provider
          <select value=${form.provider} onChange=${(e) => set({ provider: e.target.value, api_key: "" })}>
            ${data.providers.map((p) => html`<option key=${p} value=${p}>${p === "gemini" ? "Google Gemini" : "Anthropic Claude"}</option>`)}
          </select></label>
        <label class="inline-label small">Model<input value=${form.model} onInput=${(e) => set({ model: e.target.value })}
          placeholder=${data.default_models[form.provider]} /></label>
        <label class="inline-label small">API key<input type="password" value=${form.api_key} autocomplete="off"
          onInput=${(e) => set({ api_key: e.target.value })} placeholder=${keepsKey ? `Saved (${data.key_hint}); paste to replace` : "Paste your key"} /></label>
        <p class="muted small">Stored encrypted. Only the last four characters are ever shown again.</p>
      </div>`}
      <${ErrorNote} error=${saveError} />
      ${!locked && html`<div class="row"><button type="submit" class="primary" disabled=${busy || data.available_modes.length === 0}>${busy ? "Saving…" : "Save"}</button>
        ${draft && html`<button type="button" onClick=${() => setDraft(null)}>Cancel</button>`}</div>`}
      </fieldset>
    </form>
  </section>`;
}

const ROLES = ["owner", "lead", "member", "viewer"];

function Team({ me, locked }) {
  const members = useLoad(() => api.members(), []);
  const invites = useLoad(() => api.invites(), []);
  const [role, setRole] = useState("member");
  const [email, setEmail] = useState("");
  const [link, setLink] = useState(null);
  const [error, setError] = useState(null);

  async function invite(e) {
    e.preventDefault();
    setError(null);
    try {
      const created = await api.createInvite(role, email.trim().toLowerCase());
      setLink(`${window.location.origin}${created.path}`);
      setEmail("");
      invites.reload();
    } catch (err) {
      setError(err);
    }
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(link);
      toast("Invite link copied");
    } catch {
      toast("Select the link and copy it", "error");
    }
  }

  async function act(fn, done) {
    try {
      await fn();
      toast(done);
      members.reload();
      invites.reload();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function remove(member) {
    const ok = await confirmDialog({
      title: `Remove ${member.display_name}?`,
      body: "They lose access right away. Their name stays on past events and decisions. To bring them back, or to reset a forgotten password, send them a new invite.",
      confirmLabel: "Remove",
    });
    if (ok) act(() => api.removeMember(member.id), `${member.display_name} removed`);
  }

  return html`<section class="card settings-card" aria-labelledby="team-title">
    <h3 id="team-title"><${Icon} name="users" small /> Team</h3>
    ${locked ? null : html`<form class="row invite-form" onSubmit=${invite}>
      <label class="inline-label small">Role<select value=${role} onChange=${(e) => setRole(e.target.value)}>
        <option value="lead">Lead</option><option value="member">Member</option><option value="viewer">Viewer</option></select></label>
      <label class="inline-label small">Email (optional)<input type="email" value=${email} onInput=${(e) => setEmail(e.target.value)}
        placeholder="Only this person can use it" /></label>
      <button type="submit" class="primary">Create invite link</button>
    </form>`}
    <${ErrorNote} error=${error} />
    ${link && html`<div class="copy-link"><input readonly value=${link} onFocus=${(e) => e.target.select()} aria-label="Invite link" />
      <button onClick=${copy}>Copy</button>
      <p class="muted small">Send this link to your teammate. It works once and expires in 7 days; it won't be shown again.</p></div>`}

    <h4>People</h4>
    ${members.data ? html`<table class="members"><tbody>${members.data.map((m) => html`<tr key=${m.id}>
      <td>${m.display_name}${m.id === me.user_id ? html` <span class="muted small">(you)</span>` : null}</td>
      <td><select value=${m.role} disabled=${locked || m.id === me.user_id} aria-label=${`Role for ${m.display_name}`}
        onChange=${(e) => act(() => api.changeRole(m.id, e.target.value), "Role updated")}>
        ${ROLES.map((r) => html`<option key=${r} value=${r}>${r}</option>`)}</select></td>
      <td>${!locked && m.id !== me.user_id && html`<button class="link" onClick=${() => remove(m)}>Remove</button>`}</td></tr>`)}</tbody></table>`
      : html`<${Loading} label="Loading team" />`}

    ${invites.data && invites.data.length > 0 && html`<h4>Open invites</h4>
      <table class="members"><tbody>${invites.data.map((i) => html`<tr key=${i.id}>
        <td>${i.email || "Anyone with the link"}</td><td>${i.role}</td>
        <td class="muted small">expires ${new Date(i.expires_at).toLocaleDateString()}</td>
        <td><button class="link" onClick=${() => act(() => api.revokeInvite(i.id), "Invite revoked")}>Revoke</button></td></tr>`)}</tbody></table>`}
  </section>`;
}

export function SettingsPage({ me }) {
  return html`
    <div class="page-head"><div><h1>Settings</h1>
      <p>${me.tenant_name}: how Daelys reaches an AI model, and who is on your team.</p></div></div>
    ${me.is_demo && html`<p class="notice">This is the shared demo, so its AI access and team are fixed for every
      visitor. In your own workspace, owners change them here.</p>`}
    <div class="settings-grid"><${AiAccess} locked=${me.is_demo} /><${Team} me=${me} locked=${me.is_demo} /></div>`;
}
