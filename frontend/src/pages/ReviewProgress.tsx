import { useEffect, useState } from "react";
import { getReviewStatus } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import { subscribeToReview } from "../ws/reviewSocket";

interface Props {
  reviewId: string;
}

/** Pure live-status display — no navigation of its own. It used to
 * auto-navigate to `.../report` on completion (Iteration 4); that was
 * superseded almost immediately by Iteration 5's `ReviewResults`, which
 * embeds this component directly at the base review route and shows the
 * three-panel results in place once findings exist, making a navigate
 * to a *different*, less detailed route actively counter-productive.
 * See the UI Development Process Report, Iteration 5, for the full
 * reasoning. The truthful-status fix from Iteration 4 (never rendering
 * a fabricated "completed" for a failed/partial review) is unaffected
 * and stays. */
export function ReviewProgress({ reviewId }: Props) {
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