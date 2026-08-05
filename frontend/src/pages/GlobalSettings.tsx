import { useEffect, useState } from "react";
import { getGlobalSettings, updateGlobalSettings } from "../api/client";

export function GlobalSettings() {
  const [provider, setProvider] = useState("");
  const [model, setModel] = useState("");
  const [notificationsEnabled, setNotificationsEnabled] = useState(true);
  const [githubConnected, setGithubConnected] = useState(false);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    getGlobalSettings().then((s) => {
      setProvider(s.llm.provider);
      setModel(s.llm.model);
      setNotificationsEnabled(s.notifications_enabled);
      setGithubConnected(s.github.connected);
      setLoaded(true);
    });
  }, []);

  async function save() {
    await updateGlobalSettings({
      llm_provider: provider,
      llm_model: model,
      notifications_enabled: notificationsEnabled,
    });
  }

  if (!loaded) return <p>Loading…</p>;

  return (
    <section aria-label="Global settings">
      <h1>Global settings</h1>
      <label>
        LLM provider
        <input value={provider} onChange={(e) => setProvider(e.target.value)} />
      </label>
      <label>
        LLM model
        <input value={model} onChange={(e) => setModel(e.target.value)} />
      </label>
      <label>
        <input
          type="checkbox"
          checked={notificationsEnabled}
          onChange={(e) => setNotificationsEnabled(e.target.checked)}
        />
        Notifications enabled
      </label>
      <p>GitHub App: {githubConnected ? "Connected" : "Not connected"}</p>
      <button type="button" onClick={save}>
        Save
      </button>
    </section>
  );
}