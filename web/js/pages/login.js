import { api } from "../api.js";
import { Mark } from "../icons.js";
import { ErrorNote, html, navigate, useState } from "../lib.js";
import { primaryAction, useOptions } from "../options.js";
import { Collage } from "../ui.js";

const LAST_WORKSPACE = "daelys.lastWorkspace";

function remembered() {
  try {
    return window.localStorage.getItem(LAST_WORKSPACE) || "";
  } catch {
    return "";
  }
}

export function remember(slug) {
  try {
    window.localStorage.setItem(LAST_WORKSPACE, slug);
  } catch {
    // Storage can be blocked (private mode); remembering the workspace is only a convenience.
  }
}

// Every public account screen sits on the collage, in the same paper card as the workspace.
export function AuthFrame({ children }) {
  const options = useOptions();
  const action = primaryAction(options);
  const onMainAction = action.path.startsWith("/login") ? null : action;
  return html`<div class="auth on-collage">
    <div class="collage-top"><nav class="nav-pill" aria-label="Main">
      <a class="home" href="#/" aria-label="Daelys home"><${Mark} /></a>
      <a class="navlink" href="#/">Back to home</a>
      ${options && options.demo_workspace
        ? html`<button class="primary" onClick=${() => navigate(`/login/${options.demo_workspace}`)}>Open the demo <span class="arrow-chip">→</span></button>`
        : onMainAction && html`<button class="primary" onClick=${() => navigate(onMainAction.path)}>${onMainAction.label} <span class="arrow-chip">→</span></button>`}
    </nav></div>
    <${Collage}>${children}<//>
    <p class="collage-foot"><span>Daelys · ${options && options.mode === "hosted" ? "hosted" : "self-hosted"}</span></p>
  </div>`;
}

function SignIn({ workspace, onSignedIn, show, options }) {
  const [form, setForm] = useState({ tenant: workspace || remembered(), email: "", password: "" });
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const tenant = form.tenant.trim().toLowerCase();
      await api.login(tenant, form.email.trim(), form.password);
      remember(tenant);
      onSignedIn(await api.me());
    } catch (err) {
      setError(err.status === 401 ? new Error("That workspace, email and password don't match.") : err);
    } finally {
      setBusy(false);
    }
  }

  const demo = options && options.demo_workspace && form.tenant.trim() === options.demo_workspace;
  return html`<section class="paper-card" aria-labelledby="auth-title">
    <h1 id="auth-title">Welcome back</h1>
    <p class="sub">${demo ? "You're entering the demo workspace." : "Sign in to your workspace."}</p>
    ${options && options.setup_needed && html`<p class="notice">This server has no workspace yet.
      <a href="#/setup">Set up Daelys</a> to create the first one.</p>`}
    <form onSubmit=${submit}>
      <label>Workspace
        <div class="field-prefix"><span>daelys /</span>
          <input value=${form.tenant} onInput=${set("tenant")} placeholder="your-team" autocomplete="organization"
            autocapitalize="none" spellcheck="false" aria-label="Workspace" required /></div>
      </label>
      <label>Work email<input type="email" value=${form.email} onInput=${set("email")} placeholder="you@company.com"
        autocomplete="username" required /></label>
      <label class="pw">Password<input type=${showPassword ? "text" : "password"} value=${form.password}
        onInput=${set("password")} autocomplete="current-password" aria-label="Password" required />
        <button type="button" onClick=${() => setShowPassword(!showPassword)} aria-label=${showPassword ? "Hide password" : "Show password"}>
          ${showPassword ? "Hide" : "Show"}</button>
      </label>
      <${ErrorNote} error=${error} />
      <button type="submit" disabled=${busy}>${busy ? "Signing in…" : "Continue"}</button>
    </form>
    <div class="alt">
      <button class="link" onClick=${() => show("forgot")}>Forgot password?</button>
      ${options && options.signup_open
        ? html`<a class="link" href="#/signup">Create a workspace</a>`
        : html`<button class="link" onClick=${() => show("access")}>Need access?</button>`}
    </div>
    ${demo && html`<p class="hint">The demo login comes from whoever runs this server (the demo owner is
      meera@tiffinbox.example).</p>`}
  </section>`;
}

// No email is sent (free hosting has none), so these screens say exactly what to do instead.
function Info({ title, children, show }) {
  return html`<section class="paper-card" aria-labelledby="auth-title">
    <h1 id="auth-title">${title}</h1>
    ${children}
    <div class="alt"><button class="link" onClick=${() => show("signin")}>← Back to sign in</button></div>
  </section>`;
}

export function LoginPage({ workspace, onSignedIn }) {
  const [view, setView] = useState("signin");
  const options = useOptions();
  return html`<${AuthFrame}>
    ${view === "signin" && html`<${SignIn} key=${workspace || "none"} workspace=${workspace} onSignedIn=${onSignedIn} show=${setView} options=${options} />`}
    ${view === "forgot" && html`<${Info} title="Forgot your password?" show=${setView}>
      <p class="sub">Ask your workspace owner. In Settings → Team they can remove your access and send you a new
        invite link; opening it lets you choose a new password, and your history stays with your account.</p><//>`}
    ${view === "access" && html`<${Info} title="Getting access" show=${setView}>
      <p class="sub">Ask your workspace owner for an invite link. It works once, sets your role, and lets you
        choose your own password.</p>
      ${options && options.demo_workspace && html`<p class="sub">Just looking around? The demo workspace has a full launch to explore.</p>
        <button class="primary" onClick=${() => { setView("signin"); navigate(`/login/${options.demo_workspace}`); }}>Open the demo</button>`}<//>`}
  <//>`;
}
