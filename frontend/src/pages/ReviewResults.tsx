import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getReviewDiff, listReviewFindings, rerunReview, submitFeedback } from "../api/client";
import type { Finding } from "../api/schema";
import { SeverityBadge } from "../components/SeverityBadge";
import { ReviewProgress } from "./ReviewProgress";

interface Props {
  repositoryId: string;
  reviewId: string;
}

interface DiffLine {
  text: string;
  type: "meta" | "add" | "del" | "context";
  /** Line number in the *new* file version — null for removed lines and
   * diff metadata, which have no position in the reviewed result. */
  newLineNumber: number | null;
}

const HUNK_HEADER = /^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@/;

/** Minimal unified-diff line classifier — only what the Code panel needs
 * (line type + new-file line number, for the finding-select highlight).
 * Not a general-purpose diff parser. */
function parseDiffLines(diff: string): DiffLine[] {
  const lines = diff.length > 0 ? diff.split("\n") : [];
  const result: DiffLine[] = [];
  let newLine = 0;

  for (const line of lines) {
    const hunkMatch = HUNK_HEADER.exec(line);
    if (hunkMatch) {
      newLine = Number.parseInt(hunkMatch[1], 10);
      result.push({ text: line, type: "meta", newLineNumber: null });
      continue;
    }
    if (
      line.startsWith("diff --git") ||
      line.startsWith("index ") ||
      line.startsWith("--- ") ||
      line.startsWith("+++ ")
    ) {
      result.push({ text: line, type: "meta", newLineNumber: null });
      continue;
    }
    if (line.startsWith("+")) {
      result.push({ text: line, type: "add", newLineNumber: newLine });
      newLine += 1;
    } else if (line.startsWith("-")) {
      result.push({ text: line, type: "del", newLineNumber: null });
    } else {
      result.push({ text: line, type: "context", newLineNumber: newLine });
      newLine += 1;
    }
  }
  return result;
}

function countChangedLines(lines: DiffLine[]): { added: number; removed: number } {
  let added = 0;
  let removed = 0;
  for (const line of lines) {
    if (line.type === "add") added += 1;
    else if (line.type === "del") removed += 1;
  }
  return { added, removed };
}

const FEEDBACK_ACTIONS = [
  { action: "accept" as const, label: "Accept" },
  { action: "reject" as const, label: "Reject" },
  { action: "mute" as const, label: "Dismiss" },
];

/** Three-panel Files / Code-Diff / Findings interactive results view
 * (ADR-0001 item 3) — supersedes the disjoint ReviewProgress+
 * FindingsBrowser pairing at the base review route. `ReportView` stays
 * reachable separately as the full-report export (linked below), and
 * `FindingsBrowser.tsx` stays in the codebase unused by routing — its
 * filter/accept-reject logic is reproduced here, not imported, since
 * this panel also needs file-select/highlight state FindingsBrowser was
 * never built with. */
export function ReviewResults({ repositoryId, reviewId }: Props) {
  const navigate = useNavigate();

  const [findings, setFindings] = useState<Finding[]>([]);
  const [findingsError, setFindingsError] = useState<string | null>(null);
  const [severityFilter, setSeverityFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("open");

  const [selectedFile, setSelectedFile] = useState<string | null>(null);
  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(null);
  const [highlightedLine, setHighlightedLine] = useState<number | null>(null);

  const [diffText, setDiffText] = useState<string | null>(null);
  const [diffLoading, setDiffLoading] = useState(false);
  const [diffError, setDiffError] = useState<string | null>(null);

  const [rerunning, setRerunning] = useState(false);
  const [rerunError, setRerunError] = useState<string | null>(null);
  const [feedbackError, setFeedbackError] = useState<string | null>(null);

  useEffect(() => {
    listReviewFindings(reviewId, {
      severity: severityFilter || undefined,
      category: categoryFilter || undefined,
      status: statusFilter || undefined,
    })
      .then((items) => {
        setFindings(items);
        setFindingsError(null);
      })
      .catch(() => {
        setFindings([]);
        setFindingsError("Could not load findings.");
      });
  }, [reviewId, severityFilter, categoryFilter, statusFilter]);

  const filesWithFindings = useMemo(() => {
    const counts = new Map<string, number>();
    for (const f of findings) counts.set(f.file, (counts.get(f.file) ?? 0) + 1);
    return Array.from(counts.entries())
      .map(([file, count]) => ({ file, count }))
      .sort((a, b) => a.file.localeCompare(b.file));
  }, [findings]);

  useEffect(() => {
    if (!selectedFile) {
      setDiffText(null);
      setDiffError(null);
      return;
    }
    let cancelled = false;
    setDiffLoading(true);
    getReviewDiff(reviewId, selectedFile)
      .then((text) => {
        if (cancelled) return;
        setDiffText(text);
        setDiffError(null);
      })
      .catch(() => {
        if (cancelled) return;
        setDiffText(null);
        setDiffError("Could not load the diff for this file.");
      })
      .finally(() => {
        if (!cancelled) setDiffLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [reviewId, selectedFile]);

  const diffLines = useMemo(
    () => (diffText !== null ? parseDiffLines(diffText) : []),
    [diffText],
  );
  // "Lines changed" — one of ADR-0001 item 7's summary metrics — is
  // deliberately shown per-file (from the diff already fetched for the
  // Code panel), not as an upfront total: computing a total would mean
  // fetching every file's diff just to produce a summary number, which
  // is neither "already being fetched" nor cheap, and this endpoint has
  // no bulk/manifest form to get it from in one call.
  const changedLineCounts = useMemo(() => countChangedLines(diffLines), [diffLines]);

  function selectFile(file: string) {
    setSelectedFile(file);
    setHighlightedLine(null);
  }

  function handleSelectFinding(finding: Finding) {
    setSelectedFindingId(finding.finding_id);
    setHighlightedLine(finding.line_start);
    if (finding.file !== selectedFile) {
      setSelectedFile(finding.file);
    }
  }

  async function handleFeedback(
    findingId: string,
    action: "accept" | "reject" | "mute",
  ) {
    try {
      await submitFeedback(findingId, { action });
    } catch {
      // Row must not be falsely marked accepted/rejected/dismissed on a
      // failed request (STD's UI Functional Testing bar for this exact
      // interaction) — bail out before touching `findings` state at all.
      setFeedbackError("Could not record feedback for this finding.");
      return;
    }
    setFeedbackError(null);
    const nextStatus =
      action === "mute" ? "muted" : action === "accept" ? "accepted" : "rejected";
    setFindings((current) =>
      current.map((f) =>
        f.finding_id === findingId ? { ...f, status: nextStatus } : f,
      ),
    );
  }

  async function handleRerun() {
    setRerunning(true);
    setRerunError(null);
    try {
      const trigger = await rerunReview(reviewId);
      navigate(`/repos/${repositoryId}/reviews/${trigger.review_id}`);
    } catch {
      setRerunError("Could not start a re-run.");
      setRerunning(false);
    }
  }

  return (
    <div>
      <ReviewProgress reviewId={reviewId} />

      <section aria-label="Review summary">
        <p>{filesWithFindings.length} file(s) with findings</p>
        <button type="button" onClick={() => void handleRerun()} disabled={rerunning}>
          {rerunning ? "Starting re-run…" : "Re-run Review"}
        </button>
        {rerunError && <p role="alert">{rerunError}</p>}
        <p>
          <Link to={`/repos/${repositoryId}/reviews/${reviewId}/report`}>
            View full report
          </Link>
        </p>
      </section>

      <div className="results-layout responsive-columns">
        <section aria-label="Changed files">
          <h2>Files</h2>
          {filesWithFindings.length === 0 ? (
            <p>No files with findings yet.</p>
          ) : (
            <ul>
              {filesWithFindings.map(({ file, count }) => (
                <li key={file}>
                  <button
                    type="button"
                    aria-current={selectedFile === file}
                    onClick={() => selectFile(file)}
                  >
                    {file} ({count})
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section aria-label="Code diff">
          <h2>Code{selectedFile ? `: ${selectedFile}` : ""}</h2>
          {!selectedFile ? (
            <p>Select a file to view its diff.</p>
          ) : diffLoading ? (
            <p>Loading diff…</p>
          ) : diffError ? (
            <p role="alert">{diffError}</p>
          ) : (
            <>
              <p>
                +{changedLineCounts.added} −{changedLineCounts.removed}
              </p>
              <pre className="diff-view">
                {diffLines.map((line, index) => (
                  <div
                    key={index}
                    className={
                      line.newLineNumber !== null &&
                      line.newLineNumber === highlightedLine
                        ? `diff-line diff-line-${line.type} diff-line-highlight`
                        : `diff-line diff-line-${line.type}`
                    }
                  >
                    {line.text}
                  </div>
                ))}
              </pre>
            </>
          )}
        </section>

        <section aria-label="Findings">
          <h2>Findings</h2>
          <div>
            <label>
              Severity{" "}
              <select
                aria-label="Filter by severity"
                value={severityFilter}
                onChange={(e) => setSeverityFilter(e.target.value)}
              >
                <option value="">Severity: all</option>
                <option value="critical">Critical</option>
                <option value="high">High</option>
                <option value="medium">Medium</option>
                <option value="low">Low</option>
                <option value="info">Info</option>
              </select>
            </label>
            <label>
              Category{" "}
              <select
                aria-label="Filter by category"
                value={categoryFilter}
                onChange={(e) => setCategoryFilter(e.target.value)}
              >
                <option value="">Category: all</option>
                <option value="security">Security</option>
                <option value="performance">Performance</option>
                <option value="documentation">Documentation</option>
                <option value="refactoring">Refactoring</option>
              </select>
            </label>
            <label>
              Status{" "}
              <select
                aria-label="Filter by status"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
              >
                <option value="open">Status: Open</option>
                <option value="">Status: all</option>
              </select>
            </label>
          </div>

          {feedbackError && <p role="alert">{feedbackError}</p>}
          {findingsError ? (
            <p role="alert">{findingsError}</p>
          ) : findings.length === 0 ? (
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
                {findings.map((finding) => (
                  <tr
                    key={finding.finding_id}
                    aria-selected={selectedFindingId === finding.finding_id}
                  >
                    <td>
                      <SeverityBadge severity={finding.severity} />
                    </td>
                    <td>
                      {/* A <button>, not a row-level onClick: a plain
                          <tr> has no keyboard affordance at all (no tab
                          stop, no Enter/Space activation) — STD's UI
                          Accessibility Testing requires the findings
                          table be keyboard-navigable row-by-row. */}
                      <button
                        type="button"
                        className="link-button"
                        onClick={() => handleSelectFinding(finding)}
                      >
                        {finding.file}:{finding.line_start} — {finding.message}
                      </button>
                    </td>
                    <td>{finding.category}</td>
                    <td>{finding.confidence.toFixed(2)}</td>
                    <td>
                      {FEEDBACK_ACTIONS.map(({ action, label }) => (
                        <button
                          key={action}
                          type="button"
                          disabled={finding.status !== "open"}
                          onClick={() => void handleFeedback(finding.finding_id, action)}
                        >
                          {label}
                        </button>
                      ))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </div>
    </div>
  );
}