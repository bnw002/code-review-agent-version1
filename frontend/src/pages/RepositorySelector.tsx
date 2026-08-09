import { useEffect, useState } from "react";
import { listBranches, listPullRequests, listRepositories } from "../api/client";
import type { PullRequest, Repository } from "../api/schema";

interface Props {
  onSelectPullRequest?: (repositoryId: string, prNumber: number) => void;
  /** Fired whenever the selected repository changes (including back to
   * "" when cleared) — lets a parent screen (e.g. Dashboard's "Recent
   * Reviews" list) react to the selection without duplicating this
   * component's own repo/branch/PR-loading logic. */
  onRepositoryChange?: (repositoryId: string) => void;
}

export function RepositorySelector({
  onSelectPullRequest,
  onRepositoryChange,
}: Props) {
  const [repositories, setRepositories] = useState<Repository[]>([]);
  const [selectedRepo, setSelectedRepo] = useState<string>("");
  const [branches, setBranches] = useState<string[]>([]);
  const [selectedBranch, setSelectedBranch] = useState<string>("");
  const [pullRequests, setPullRequests] = useState<PullRequest[]>([]);

  useEffect(() => {
    listRepositories().then(setRepositories).catch(() => setRepositories([]));
  }, []);

  useEffect(() => {
    onRepositoryChange?.(selectedRepo);
    if (!selectedRepo) {
      setBranches([]);
      setSelectedBranch("");
      setPullRequests([]);
      return;
    }
    listBranches(selectedRepo)
      .then((items) => {
        setBranches(items);
        setSelectedBranch(items[0] ?? "");
      })
      .catch(() => setBranches([]));
    listPullRequests(selectedRepo)
      .then(setPullRequests)
      .catch(() => setPullRequests([]));
  }, [selectedRepo]);

  return (
    <section aria-label="Repository selector">
      <h1>Repositories</h1>
      <select
        aria-label="Select a repository"
        value={selectedRepo}
        onChange={(e) => setSelectedRepo(e.target.value)}
      >
        <option value="">Select a repository</option>
        {repositories.map((r) => (
          <option key={r.id} value={r.id}>
            {r.owner}/{r.name}
          </option>
        ))}
      </select>

      {selectedRepo && (
        <select
          aria-label="Select a branch"
          value={selectedBranch}
          onChange={(e) => setSelectedBranch(e.target.value)}
        >
          {branches.map((b) => (
            <option key={b} value={b}>
              {b}
            </option>
          ))}
        </select>
      )}

      {selectedRepo && (
        <ul aria-label="Open pull requests">
          {pullRequests.map((pr) => (
            <li key={pr.number}>
              <button
                type="button"
                onClick={() => onSelectPullRequest?.(selectedRepo, pr.number)}
              >
                #{pr.number} — {pr.title} ({pr.author})
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}