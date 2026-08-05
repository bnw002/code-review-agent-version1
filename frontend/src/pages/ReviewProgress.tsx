import { useEffect, useState } from "react";
import { getReviewStatus } from "../api/client";
import { subscribeToReview } from "../ws/reviewSocket";

interface Props {
  reviewId: string;
}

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
          setStatus("completed");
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
        Status: <strong>{status}</strong>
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