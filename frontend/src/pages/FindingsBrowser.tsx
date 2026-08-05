import { useEffect, useState } from "react";
import { submitFeedback, listReviewFindings } from "../api/client";
import type { Finding } from "../api/schema";

interface Props {
  reviewId: string;
}

export function FindingsBrowser({ reviewId }: Props) {
  const [findings, setFindings] = useState<Finding[]>([]);
  const [severity, setSeverity] = useState("");
  const [category, setCategory] = useState("");
  const [status, setStatus] = useState("open");

  useEffect(() => {
    listReviewFindings(reviewId, {
      severity: severity || undefined,
      category: category || undefined,
      status: status || undefined,
    })
      .then(setFindings)
      .catch(() => setFindings([]));
  }, [reviewId, severity, category, status]);

  async function handleFeedback(findingId: string, action: "accept" | "reject") {
    await submitFeedback(findingId, { action });
    setFindings((current) =>
      current.map((f) => (f.finding_id === findingId ? { ...f, status: action } : f)),
    );
  }

  return (
    <section aria-label="Findings browser">
      <div>
        <select
          aria-label="Filter by severity"
          value={severity}
          onChange={(e) => setSeverity(e.target.value)}
        >
          <option value="">Severity: all</option>
          <option value="critical">Critical</option>
          <option value="high">High</option>
          <option value="medium">Medium</option>
          <option value="low">Low</option>
          <option value="info">Info</option>
        </select>
        <select
          aria-label="Filter by category"
          value={category}
          onChange={(e) => setCategory(e.target.value)}
        >
          <option value="">Category: all</option>
          <option value="security">Security</option>
          <option value="performance">Performance</option>
          <option value="documentation">Documentation</option>
          <option value="refactoring">Refactoring</option>
        </select>
        <select
          aria-label="Filter by status"
          value={status}
          onChange={(e) => setStatus(e.target.value)}
        >
          <option value="open">Status: Open</option>
          <option value="">Status: all</option>
        </select>
      </div>

      {findings.length === 0 ? (
        <p>No findings match the current filters.</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th>Sev</th>
              <th>Finding</th>
              <th>Category</th>
              <th>Conf.</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {findings.map((f) => (
              <tr key={f.finding_id}>
                <td>{f.severity}</td>
                <td>
                  {f.file}:{f.line_start} — {f.message}
                </td>
                <td>{f.category}</td>
                <td>{f.confidence.toFixed(2)}</td>
                <td>
                  <button
                    type="button"
                    disabled={f.status !== "open"}
                    onClick={() => handleFeedback(f.finding_id, "accept")}
                  >
                    Accept
                  </button>
                  <button
                    type="button"
                    disabled={f.status !== "open"}
                    onClick={() => handleFeedback(f.finding_id, "reject")}
                  >
                    Reject
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}