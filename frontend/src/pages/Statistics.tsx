import { useEffect, useState } from "react";
import { getRepositoryStats } from "../api/client";
import type { RepositoryStats } from "../api/schema";

interface Props {
  repositoryId: string;
}

export function Statistics({ repositoryId }: Props) {
  const [stats, setStats] = useState<RepositoryStats | null>(null);

  useEffect(() => {
    getRepositoryStats(repositoryId, 90).then(setStats);
  }, [repositoryId]);

  if (!stats) return <p>Loading…</p>;

  const categories = Object.entries(stats.findings_by_category);
  if (categories.length === 0) {
    return <p>No findings in the last 90 days.</p>;
  }

  return (
    <section aria-label="Repository statistics">
      <h2>Findings by category (90d)</h2>
      <ul>
        {categories.map(([category, count]) => (
          <li key={category}>
            {category}: {count}
          </li>
        ))}
      </ul>
      <p>
        Acceptance rate:{" "}
        {stats.acceptance_rate === null
          ? "no feedback yet"
          : `${Math.round(stats.acceptance_rate * 100)}%`}
      </p>
    </section>
  );
}