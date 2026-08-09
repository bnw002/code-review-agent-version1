const STATUS_LABELS: Record<string, string> = {
  // Review statuses (app/core/entities/review.py::ReviewStatus)
  queued: "Queued",
  running: "Running",
  completed: "Completed",
  failed: "Failed",
  partial_timeout: "Partial (Timeout)",
  partial_budget_exceeded: "Partial (Budget Exceeded)",
  // Finding statuses (app/core/entities/finding.py::FindingStatus)
  open: "Open",
  accepted: "Accepted",
  rejected: "Rejected",
  edited: "Edited",
  muted: "Muted",
};

interface Props {
  status: string;
}

/** Shared across review and finding contexts (both are plain `status`
 * strings on their respective DTOs) — presentational only, same
 * text-label-always convention as SeverityBadge. */
export function StatusBadge({ status }: Props) {
  return (
    <span className={`badge badge-status-${status}`}>
      {STATUS_LABELS[status] ?? status}
    </span>
  );
}