// What this server offers (first-run setup, open signup, a demo workspace), fetched once per page load.
// Buttons across the public pages use it so they never point at something this install doesn't have.
import { api } from "./api.js";
import { useEffect, useState } from "./lib.js";

let pending = null;

export function loadOptions() {
  if (!pending) pending = api.options().catch(() => ({ mode: "self_hosted", setup_needed: false, signup_open: false, demo_workspace: null }));
  return pending;
}

export function useOptions() {
  const [options, setOptions] = useState(null);
  useEffect(() => {
    loadOptions().then(setOptions);
  }, []);
  return options;
}

// The main call to action for a visitor who isn't signed in.
export function primaryAction(options) {
  if (!options) return { label: "Sign in", path: "/login" };
  if (options.setup_needed) return { label: "Set up Daelys", path: "/setup" };
  if (options.demo_workspace) return { label: "Open the demo", path: `/login/${options.demo_workspace}` };
  if (options.signup_open) return { label: "Create a workspace", path: "/signup" };
  return { label: "Sign in", path: "/login" };
}
