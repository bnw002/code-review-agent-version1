import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { listRepositories, listReviews } from "../api/client";
import type { Repository, ReviewSummary } from "../api/schema";
import { StatusBadge } from "../components/StatusBadge";

const PAGE_SIZE = 20;

const STATUS_OPTIONS = [
  { value: "", label: "Status: all" },
  { value: "queued", label: "Queued" },
  { value: "running", label: "Running" },
  { value: "completed", label: "Completed" },
  { value: "failed", label: "Failed" },
  { value: "partial_timeout", label: "Partial (Timeout)" },
  { value: "partial_budget_exceeded", label: "Partial (Budget Exceeded)" },
];

/** Dedicated history screen (ADR-0001 item 2), split out of the
 * combined findings-browser-as-history component. `GET /api/v1/reviews`
 * has never supported a cross-repository query (Iteration 1 finding), so
 * — same as Dashboard's "Recent Reviews" — this screen owns its own
 * repository selector rather than assuming one was already picked
 * elsewhere; it's reachable directly from the nav bar, not only via
 * Dashboard's "View full history" link. */
export function ReviewHistory() {
  const [repositories, setRepositories] = useState<Repository[]>([]);
  const [repositoriesError, setRepositoriesError] = useState<string | null>(
    null,
  );
  const [repositoryId, setRepositoryId] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [page, setPage] = useState(1);

  const [reviews, setReviews] = useState<ReviewSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listRepositories()
      .then((items) => {
        setRepositories(items);
        setRepositoriesError(null);
      })
      .catch(() => {
        setRepositories([]);
        setRepositoriesError("Could not load repositories.");
      });
  }, []);

  useEffect(() => {
    setPage(1);
  }, [repositoryId, statusFilter]);

  useEffect(() => {
    if (!repositoryId) {
      setReviews([]);
      setTotal(0);
      setError(null);
      return;
    }
    let cancelled = false;
    listReviews({
      repositoryId,
      status: statusFilter || undefined,
      page,
      pageSize: PAGE_SIZE,
    })
      .then((result) => {
        if (cancelled) return;
        setReviews(result.items);
        setTotal(result.total);
        setError(null);
      })
      .catch(() => {
        if (cancelled) return;
        setReviews([]);
        setTotal(0);
        setError("Could not load review history.");
      });
    return () => {
      cancelled = true;
    };
  }, [repositoryId, statusFilter, page]);

  const hasNextPage = page * PAGE_SIZE < total;

  return (
    <section aria-label="Review history">
      <h1>Review History</h1>
      {repositoriesError && <p role="alert">{repositoriesError}</p>}
      <div>
        <label>
          Repository{" "}
          <select
            aria-label="Select a repository"
            value={repositoryId}
            onChange={(e) => setRepositoryId(e.target.value)}
          >
            <option value="">Select a repository</option>
            {repositories.map((repository) => (
              <option key={repository.id} value={repository.id}>
                {repository.owner}/{repository.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Status{" "}
          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            {STATUS_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
      </div>

      {!repositoryId ? (
        <p>Select a repository to view its review history.</p>
      ) : error ? (
        <p role="alert">{error}</p>
      ) : reviews.length === 0 ? (
        <p>No reviews found.</p>
      ) : (
        <>
          <table>
            <thead>
              <tr>
                <th>Target</th>
                <th>Repository</th>
                <th>Started</th>
                <th>Status</th>
                <th>Findings</th>
              </tr>
            </thead>
            <tbody>
              {reviews.map((review) => (
                <tr key={review.review_id}>
                  <td>
                    <Link
                      to={`/repos/${repositoryId}/reviews/${review.review_id}/report`}
                    >
                      {review.target}
                    </Link>
                  </td>
                  <td>{review.repository}</td>
                  <td>{new Date(review.started_at).toLocaleString()}</td>
                  <td>
                    <StatusBadge status={review.status} />
                  </td>
                  <td>{review.findings_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div>
            <button
              type="button"
              disabled={page === 1}
              onClick={() => setPage((p) => p - 1)}
            >
              Previous
            </button>
            <span> Page {page} </span>
            <button
              type="button"
              disabled={!hasNextPage}
              onClick={() => setPage((p) => p + 1)}
            >
              Next
            </button>
          </div>
        </>
      )}
    </section>
  );
}