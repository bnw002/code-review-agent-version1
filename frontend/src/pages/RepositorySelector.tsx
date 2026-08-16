import { useEffect, useMemo, useState } from "react";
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
  const [repositoriesError, setRepositoriesError] = useState<string | null>(
    null,
  );
  const [selectedRepo, setSelectedRepo] = useState<string>("");
  const [branches, setBranches] = useState<string[]>([]);
  const [selectedBranch, setSelectedBranch] = useState<string>("");
  const [pullRequests, setPullRequests] = useState<PullRequest[]>([]);
  const [pullRequestsError, setPullRequestsError] = useState<string | null>(
    null,
  );

  useEffect(() => {
    listRepositories()
      .then((items) => {
        setRepositories(items);
        setRepositoriesError(null);
      })
      .catch(() => {
        setRepositories([]);
        // Branch/PR fetch failures below stay fail-open-to-empty on
        // purpose — that mirrors the backend's own deliberate degrade
        // for those two specifically (app/api/v1/repositories.py: a
        // GitHub-side hiccup on an already-registered repo's branches/
        // PRs returns 200 + empty, not an error, since the repo browse
        // itself didn't fail). The repository list has no such backend
        // degrade to lean on, and STD's own UI Functional Testing table
        // calls out exactly this case: "Repo list load failure ->
        // visible error, not blank screen" — an empty list here would
        // be indistinguishable from "you have no repositories."
        setRepositoriesError("Could not load repositories.");
      });
  }, []);

  useEffect(() => {
    onRepositoryChange?.(selectedRepo);
    if (!selectedRepo) {
      setBranches([]);
      setSelectedBranch("");
      setPullRequests([]);
      setPullRequestsError(null);
      return;
    }
    // Branches have no visible-error requirement anywhere (STD's Screen
    // 1 row and the UI development prompt's §15 error list both name
    // "Pull request cannot be loaded" explicitly; neither names
    // branches) — stays fail-open-to-empty. Pull requests are named
    // explicitly, so a genuine fetch failure (not GitHub's own
    // documented empty-on-hiccup degrade, app/api/v1/repositories.py —
    // a *rejected* promise here means something failed on our side of
    // that call) gets a real, visible message instead.
    listBranches(selectedRepo)
      .then((items) => {
        setBranches(items);
        // Deliberately not defaulting to `items[0]` here (as a purely
        // decorative version of this control once did): now that a
        // branch selection actively filters "Open pull requests" below,
        // auto-picking a branch would silently hide PRs on page load
        // before the user made any choice. "" (no filter) is the only
        // default that doesn't surprise anyone.
        setSelectedBranch("");
      })
      .catch(() => setBranches([]));
    listPullRequests(selectedRepo)
      .then((items) => {
        setPullRequests(items);
        setPullRequestsError(null);
      })
      .catch(() => {
        setPullRequests([]);
        setPullRequestsError("Pull request cannot be loaded.");
      });
  }, [selectedRepo]);

  // A PR with unknown branch data (`branch: null` — see PullRequest's own
  // comment: the MCP-primary path doesn't guarantee it) stays visible
  // under any filter rather than being silently dropped for data we
  // simply don't have — excluding it would be a false negative, not an
  // honest "doesn't match."
  const filteredPullRequests = useMemo(
    () =>
      selectedBranch
        ? pullRequests.filter(
            (pr) => pr.branch == null || pr.branch === selectedBranch,
          )
        : pullRequests,
    [pullRequests, selectedBranch],
  );

  return (
    <section aria-label="Repository selector">
      <h1>Repositories</h1>
      {repositoriesError && <p role="alert">{repositoriesError}</p>}
      <label>
        Repository{" "}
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
      </label>

      {selectedRepo && (
        <label>
          Branch{" "}
          <select
            aria-label="Select a branch"
            value={selectedBranch}
            onChange={(e) => setSelectedBranch(e.target.value)}
          >
            {/* A placeholder option, same as the repository select above,
                is required here for two reasons: (1) without it, a
                repository with zero branches renders this <select> with
                no <option> children at all — a near-invisible empty box
                that is visually indistinguishable from the control not
                existing; (2) `aria-label` alone gives it an accessible
                name for assistive tech, but no *visible* on-screen text —
                wrapping it in a <label> with visible "Branch" text fixes
                that for sighted users too. Found via the running UI: every
                repository in the local dev database (test fixtures) has
                zero branches, which is exactly the condition that exposed
                this. */}
            <option value="">Select a branch</option>
            {branches.map((b) => (
              <option key={b} value={b}>
                {b}
              </option>
            ))}
          </select>
        </label>
      )}

      {selectedRepo && pullRequestsError && (
        <p role="alert">{pullRequestsError}</p>
      )}

      {selectedRepo && selectedBranch && filteredPullRequests.length === 0 && (
        <p>No open pull requests target the selected branch.</p>
      )}

      {selectedRepo && (
        <ul aria-label="Open pull requests">
          {filteredPullRequests.map((pr) => (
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