import { useEffect, useState } from "react";
import { getRepositoryConfig, updateRepositoryConfig } from "../api/client";
import type { RepositoryConfig as RepositoryConfigDto } from "../api/schema";

interface Props {
  repositoryId: string;
}

const _KNOWN_ENGINES = ["security", "performance", "documentation", "refactoring"];

export function RepositoryConfig({ repositoryId }: Props) {
  const [config, setConfig] = useState<RepositoryConfigDto | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    getRepositoryConfig(repositoryId).then(setConfig);
  }, [repositoryId]);

  async function save() {
    if (!config) return;
    const updated = await updateRepositoryConfig(repositoryId, config);
    setConfig(updated);
    setSaved(true);
  }

  function toggleEngine(engine: string, enabled: boolean) {
    if (!config) return;
    setSaved(false);
    setConfig({
      ...config,
      enabled_engines: enabled
        ? [...config.enabled_engines, engine]
        : config.enabled_engines.filter((e) => e !== engine),
    });
  }

  if (!config) return <p>Loading…</p>;

  return (
    <section aria-label="Repository configuration">
      <h2>Enabled engines</h2>
      {_KNOWN_ENGINES.map((engine) => (
        <label key={engine}>
          <input
            type="checkbox"
            checked={config.enabled_engines.includes(engine)}
            onChange={(e) => toggleEngine(engine, e.target.checked)}
          />
          {engine}
        </label>
      ))}

      <h2>Suppressed rule IDs</h2>
      <ul>
        {config.suppressions.map((ruleId) => (
          <li key={ruleId}>{ruleId}</li>
        ))}
      </ul>

      <button type="button" onClick={save}>
        Save configuration
      </button>
      {saved && <span role="status"> Saved.</span>}
    </section>
  );
}