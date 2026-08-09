import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { listReviews, triggerReview } from "../api/client";
import type { ReviewSummary } from "../api/schema";
import { StatusBadge } from "../components/StatusBadge";
import { RepositorySelector } from "./RepositorySelector";

const RECENT_REVIEWS_PAGE_SIZE = 10;

/** Landing screen (ADR-0001 item 1) — supersedes the old inline
 * `HomePage` in `App.tsx`. Composes the existing `RepositorySelector`
 * for the trigger flow (no logic duplicated) and adds a "Recent
 * Reviews" list backed by the existing `GET /api/v1/reviews`. That
 * endpoint requires `repository_id` (it has never supported a
 * cross-repository query — see the UI Development Process Report §3.6
 * finding 2), so "recent" here means "recent for the selected
 * repository," not a global activity feed. */
export function Dashboard() {
  const navigate = useNavigate();
  const [repositoryId, setRepositoryId] = useState("");
  const [recentReviews, setRecentReviews] = useState<ReviewSummary[]>([]);
  const [recentReviewsError, setRecentReviewsError] = useState<string | null>(
    null,
  );

  useEffect(() => {
    if (!repositoryId) {
      setRecentReviews([]);
      setRecentReviewsError(null);
      return;
    }
    let cancelled = false;
    listReviews({ repositoryId, page: 1, pageSize: RECENT_REVIEWS_PAGE_SIZE })
      .then((result) => {
        if (cancelled) return;
        setRecentReviews(result.items);
        setRecentReviewsError(null);
      })
      .catch(() => {
        if (cancelled) return;
        setRecentReviews([]);
        setRecentReviewsError("Could not load recent reviews.");
      });
    return () => {
      cancelled = true;
    };
  }, [repositoryId]);

  async function handleSelectPullRequest(
    selectedRepositoryId: string,
    prNumber: number,
  ) {
    const trigger = await triggerReview({
      repository_id: selectedRepositoryId,
      target: { type: "pull_request", pr_number: prNumber },
    });
    navigate(`/repos/${selectedRepositoryId}/reviews/${trigger.review_id}`);
  }

  return (
    <div>
      <RepositorySelector
        onRepositoryChange={setRepositoryId}
        onSelectPullRequest={handleSelectPullRequest}
      />
      <section aria-label="Recent reviews">
        <h2>Recent Reviews</h2>
        {!repositoryId ? (
          <p>Select a repository above to see its recent reviews.</p>
        ) : recentReviewsError ? (
          <p role="alert">{recentReviewsError}</p>
        ) : recentReviews.length === 0 ? (
          <p>No reviews yet for this repository.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Target</th>
                <th>Status</th>
                <th>Findings</th>
                <th>Started</th>
              </tr>
            </thead>
            <tbody>
              {recentReviews.map((review) => (
                <tr key={review.review_id}>
                  <td>
                    <Link
                      to={`/repos/${repositoryId}/reviews/${review.review_id}`}
                    >
                      {review.target}
                    </Link>
                  </td>
                  <td>
                    <StatusBadge status={review.status} />
                  </td>
                  <td>{review.findings_count}</td>
                  <td>{new Date(review.started_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p>
          <Link to="/history">View full history</Link>
        </p>
      </section>
    </div>
  );
}