// Getting a team into Daelys without anyone touching the server: first-run setup on a team's own copy,
// signup on a hosted server, and accepting an invite link from a workspace owner.
import { api } from "../api.js";
import { ErrorNote, html, navigate, useEffect, useState } from "../lib.js";
import { useOptions } from "../options.js";
import { Loading } from "../ui.js";
import { AuthFrame, remember } from "./login.js";

const slugify = (name) =>
  name.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 63);

function PasswordField({ value, onInput, label = "Password" }) {
  const [show, setShow] = useState(false);
  return html`<label class="pw">${label}<input type=${show ? "text" : "password"} value=${value} onInput=${onInput}
      autocomplete="new-password" minlength="10" maxlength="128" aria-label=${label} required />
    <button type="button" onClick=${() => setShow(!show)} aria-label=${show ? "Hide password" : "Show password"}>${show ? "Hide" : "Show"}</button>
  </label><span class="field-help under">At least 10 characters.</span>`;
}

// One form for both first-run setup (self-hosted) and signup (hosted): a workspace and its owner.
function NewWorkspace({ kind, onSignedIn }) {
  const [form, setForm] = useState({ workspace_name: "", slug: "", display_name: "", email: "", password: "" });
  const [slugEdited, setSlugEdited] = useState(false);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });
  const setName = (e) => {
    const name = e.target.value;
    setForm({ ...form, workspace_name: name, slug: slugEdited ? form.slug : slugify(name) });
  };

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body = { ...form, email: form.email.trim().toLowerCase(), slug: form.slug.trim() };
      await (kind === "setup" ? api.setup(body) : api.signup(body));
      remember(body.slug);
      onSignedIn(await api.me());
      navigate("/settings");
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return html`<section class="paper-card" aria-labelledby="auth-title">
    <h1 id="auth-title">${kind === "setup" ? "Set up Daelys" : "Create your workspace"}</h1>
    <p class="sub">${kind === "setup"
      ? "This copy of Daelys is new. Create your team's workspace; you'll be its owner and can invite everyone else."
      : "A workspace for your team. You'll be its owner, and you can invite your team right after."}</p>
    <form onSubmit=${submit}>
      <label>Team or company name<input value=${form.workspace_name} onInput=${setName} maxlength="80" required /></label>
      <label>Workspace address
        <div class="field-prefix"><span>daelys /</span>
          <input value=${form.slug} onInput=${(e) => { setSlugEdited(true); set("slug")(e); }} pattern="[a-z0-9][a-z0-9-]{1,62}"
            autocapitalize="none" spellcheck="false" aria-label="Workspace address" required /></div>
        <span class="field-help">Lowercase letters, numbers and dashes. Your team signs in with it.</span>
      </label>
      <label>Your name<input value=${form.display_name} onInput=${set("display_name")} maxlength="80" autocomplete="name" required /></label>
      <label>Work email<input type="email" value=${form.email} onInput=${set("email")} autocomplete="username" required /></label>
      <${PasswordField} value=${form.password} onInput=${set("password")} />
      <${ErrorNote} error=${error} />
      <button type="submit" disabled=${busy}>${busy ? "Creating…" : "Create workspace"}</button>
    </form>
    <div class="alt"><a class="link" href="#/login">I already have an account</a></div>
  </section>`;
}

export function SetupPage({ onSignedIn }) {
  const options = useOptions();
  if (!options) return html`<${AuthFrame}><${Loading} label="Checking this server" /><//>`;
  if (!options.setup_needed) {
    return html`<${AuthFrame}><section class="paper-card"><h1 id="auth-title">Already set up</h1>
      <p class="sub">This copy of Daelys already has a workspace. Ask its owner for an invite link.</p>
      <div class="alt"><a class="link" href="#/login">Go to sign in</a></div></section><//>`;
  }
  return html`<${AuthFrame}><${NewWorkspace} kind="setup" onSignedIn=${onSignedIn} /><//>`;
}

export function SignupPage({ onSignedIn }) {
  const options = useOptions();
  if (!options) return html`<${AuthFrame}><${Loading} label="Checking this server" /><//>`;
  if (!options.signup_open) {
    return html`<${AuthFrame}><section class="paper-card"><h1 id="auth-title">Signup is closed here</h1>
      <p class="sub">This copy of Daelys belongs to one team. Ask its owner for an invite link.</p>
      <div class="alt"><a class="link" href="#/login">Go to sign in</a></div></section><//>`;
  }
  return html`<${AuthFrame}><${NewWorkspace} kind="signup" onSignedIn=${onSignedIn} /><//>`;
}

const ROLE_TEXT = {
  lead: "a lead: you can approve fixes for your projects",
  member: "a member: you can work on tasks, comment and upload meetings",
  viewer: "a viewer: you can read the board and summaries",
};

export function JoinPage({ slug, token, onSignedIn }) {
  const [invite, setInvite] = useState(undefined); // undefined = loading, null = invalid
  const [form, setForm] = useState({ display_name: "", email: "", password: "" });
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });

  useEffect(() => {
    api.invite(slug, token).then((data) => {
      setInvite(data);
      if (data.email) setForm((f) => ({ ...f, email: data.email }));
    }).catch(() => setInvite(null));
  }, [slug, token]);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.acceptInvite({ tenant: slug, token, ...form, email: form.email.trim().toLowerCase() });
      remember(slug);
      onSignedIn(await api.me());
      navigate("/projects");
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  if (invite === undefined) return html`<${AuthFrame}><${Loading} label="Opening your invite" /><//>`;
  if (invite === null) {
    return html`<${AuthFrame}><section class="paper-card"><h1 id="auth-title">This invite doesn't work</h1>
      <p class="sub">It may be used already, expired (links last 7 days) or revoked. Ask your workspace owner for a new one.</p>
      <div class="alt"><a class="link" href="#/login">Go to sign in</a></div></section><//>`;
  }
  return html`<${AuthFrame}><section class="paper-card" aria-labelledby="auth-title">
    <h1 id="auth-title">Join ${invite.workspace_name}</h1>
    <p class="sub">You're invited as ${ROLE_TEXT[invite.role] || invite.role}.</p>
    <form onSubmit=${submit}>
      <label>Your name<input value=${form.display_name} onInput=${set("display_name")} maxlength="80" autocomplete="name" required /></label>
      <label>Work email<input type="email" value=${form.email} onInput=${set("email")} autocomplete="username"
        readonly=${Boolean(invite.email)} required /></label>
      <${PasswordField} value=${form.password} onInput=${set("password")} label="Choose a password" />
      <${ErrorNote} error=${error} />
      <button type="submit" disabled=${busy}>${busy ? "Joining…" : "Join workspace"}</button>
    </form>
  </section><//>`;
}

// "Open the demo" on a server whose demo is public: one request signs the visitor in, then the board opens.
export function DemoEntry({ onSignedIn }) {
  const [error, setError] = useState(null);
  useEffect(() => {
    api.enterDemo()
      .then(() => api.session())
      .then((me) => { onSignedIn(me); navigate("/projects"); })
      .catch(setError);
  }, []);
  return html`<${AuthFrame}>${error
    ? html`<section class="paper-card"><h1 id="auth-title">The demo isn't open here</h1><${ErrorNote} error=${error} />
        <div class="alt"><a class="link" href="#/login">Go to sign in</a></div></section>`
    : html`<${Loading} label="Opening the demo" />`}<//>`;
}

export function NotFound() {
  return html`<div class="page-head"><div><h1>Page not found</h1>
    <p>That address doesn't match anything in Daelys.</p></div></div>
    <p><a class="link" href="#/projects">Back to projects</a></p>`;
}
