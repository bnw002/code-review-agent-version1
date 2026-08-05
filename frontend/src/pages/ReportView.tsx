import { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import { getReviewReportMarkdown, listReviewFindings } from "../api/client";
import type { Finding } from "../api/schema";

interface Props {
  reviewId: string;
}

export function ReportView({ reviewId }: Props) {
  const [report, setReport] = useState<string>("");
  const [findings, setFindings] = useState<Finding[]>([]);

  useEffect(() => {
    getReviewReportMarkdown(reviewId).then(setReport);
    listReviewFindings(reviewId).then(setFindings);
  }, [reviewId]);

  return (
    <section aria-label="Review report">
      <ReactMarkdown>{report}</ReactMarkdown>
      <h2>Findings</h2>
      <ul>
        {findings.map((f) => (
          <li key={f.finding_id}>
            [{f.severity}] {f.file}:{f.line_start} — {f.message}
          </li>
        ))}
      </ul>
    </section>
  );
}