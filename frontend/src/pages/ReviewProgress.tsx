import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { getReviewStatus } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import { subscribeToReview, TERMINAL_REVIEW_STATUSES } from "../ws/reviewSocket";

interface Props {
  repositoryId: string;
  reviewId: string;
}

export function ReviewProgress({ repositoryId, reviewId }: Props) {
  const navigate = useNavigate();
  const [status, setStatus] = useState<string>("queued");
  const [stage, setStage] = useState<string>("");
  const [completedEngines, setCompletedEngines] = useState(0);
  const [totalEngines, setTotalEngines] = useState(0);
  const [findingsCount, setFindingsCount] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getReviewStatus(reviewId)
      .then((s) => {
        setStatus(s.status);
        setStage(s.progress.stage);
        setCompletedEngines(s.progress.completed_engines);
        setTotalEngines(s.progress.total_engines);
        setFindingsCount(s.findings_count);
      })
      .catch(() => {
        /* covered by the WebSocket's first message once it connects */
      });

    const unsubscribe = subscribeToReview(
      reviewId,
      (update) => {
        if (update.event === "progress") {
          setStatus("running");
          setStage(update.stage);
          setCompletedEngines(update.completed);
          setTotalEngines(update.total);
        } else if (update.event === "completed") {
          // The real outcome, never a fabricated "completed" — a review
          // can end failed/partial_timeout/partial_budget_exceeded too
          // (backend fix: `ReviewOrchestrator.run_review` now includes
          // `status` on this event; see the UI Development Process
          // Report, Iteration 4).
          setStatus(update.status);
          setFindingsCount(update.findings_count);
        }
      },
      (code) => setError(code === 4401 ? "Session expired" : "Review not found"),
    );

    return unsubscribe;
  }, [reviewId]);

  useEffect(() => {
    // The backend makes the report available for every terminal status,
    // not just "completed" (`app/api/v1/reviews.py::_TERMINAL_STATUSES`)
    // — sitting on a static "Status: failed" screen with no way forward
    // would be worse than navigating to the report, which still shows
    // whatever findings were gathered before a failure/partial outcome.
    if (TERMINAL_REVIEW_STATUSES.has(status)) {
      navigate(`/repos/${repositoryId}/reviews/${reviewId}/report`);
    }
  }, [status, repositoryId, reviewId, navigate]);

  if (error) return <p role="alert">{error}</p>;

  return (
    <section aria-label="Review progress">
      <p>
        Status: <StatusBadge status={status} />
      </p>
      {status === "running" && (
        <p>
          {stage} ({completedEngines}/{totalEngines} engines)
        </p>
      )}
      {findingsCount !== null && <p>{findingsCount} finding(s)</p>}
    </section>
  );
}