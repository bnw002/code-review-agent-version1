import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import type { Finding } from "../api/schema";
import { getSelectAccessibilityIssues } from "../testUtils/formAccessibility";
import * as reviewSocket from "../ws/reviewSocket";
import { ReviewResults } from "./ReviewResults";

vi.mock("../api/client");
vi.mock("../ws/reviewSocket", async (importOriginal) => ({
  ...(await importOriginal<typeof reviewSocket>()),
  subscribeToReview: vi.fn(),
}));

const mockedClient = vi.mocked(client);
const mockedSubscribe = vi.mocked(reviewSocket.subscribeToReview);

const FINDING_A: Finding = {
  finding_id: "f-1",
  severity: "high",
  category: "security",
  message: "Hardcoded API key",
  file: "config.py",
  line_start: 41,
  line_end: 41,
  confidence: 0.94,
  suggested_patch: null,
  status: "open",
};
const FINDING_B: Finding = {
  finding_id: "f-2",
  severity: "medium",
  category: "performance",
  message: "N+1 query",
  file: "app/db.py",
  line_start: 10,
  line_end: 12,
  confidence: 0.7,
  suggested_patch: null,
  status: "open",
};

// Hunk starts the new-file side at line 41, with the added line as the
// very first line after the header, so its computed new-line-number
// matches FINDING_A.line_start exactly (41) — required for the
// highlight test below.
const SAMPLE_DIFF = `diff --git a/config.py b/config.py
index 111..222 100644
--- a/config.py
+++ b/config.py
@@ -41,1 +41,1 @@
-API_KEY = "old"
+API_KEY = "hardcoded-value"
`;

function renderResults() {
  return render(
    <MemoryRouter initialEntries={["/repos/repo-1/reviews/rev-1"]}>
      <Routes>
        <Route
          path="/repos/:repositoryId/reviews/:reviewId"
          element={<ReviewResults repositoryId="repo-1" reviewId="rev-1" />}
        />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.resetAllMocks();
  mockedSubscribe.mockReturnValue(() => {});
  mockedClient.getReviewStatus.mockResolvedValue({
    review_id: "rev-1",
    status: "completed",
    progress: { stage: "done", completed_engines: 1, total_engines: 1 },
    findings_count: 2,
    started_at: "2026-08-09T10:00:00Z",
    completed_at: "2026-08-09T10:05:00Z",
  });
  mockedClient.listReviewFindings.mockResolvedValue([FINDING_A, FINDING_B]);
});

describe("ReviewResults", () => {
  it("lists files derived from findings and loads a file's diff on selection", async () => {
    mockedClient.getReviewDiff.mockResolvedValue(SAMPLE_DIFF);

    renderResults();

    expect(await screen.findByText("config.py (1)")).toBeInTheDocument();
    expect(await screen.findByText("app/db.py (1)")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "config.py (1)" }));

    expect(
      await screen.findByText('API_KEY = "hardcoded-value"', { exact: false }),
    ).toBeInTheDocument();
    expect(mockedClient.getReviewDiff).toHaveBeenCalledWith("rev-1", "config.py");
  });

  it("selecting a finding loads its file's diff and highlights its line", async () => {
    mockedClient.getReviewDiff.mockResolvedValue(SAMPLE_DIFF);

    renderResults();
    // A <button>, not the row itself — clicking the row directly no
    // longer selects anything (Iteration 7: plain <tr onClick> isn't
    // keyboard-reachable, so the click moved onto this button).
    await userEvent.click(
      await screen.findByRole("button", { name: /Hardcoded API key/ }),
    );

    expect(mockedClient.getReviewDiff).toHaveBeenCalledWith("rev-1", "config.py");
    const highlightedLine = await screen.findByText(
      'API_KEY = "hardcoded-value"',
      { exact: false },
    );
    expect(highlightedLine).toHaveClass("diff-line-highlight");
  });

  it("Dismiss calls the mute feedback action and disables that row's actions", async () => {
    mockedClient.submitFeedback.mockResolvedValue({
      feedback_id: "fb-1",
      finding_id: "f-1",
      action: "mute",
      recorded_at: "2026-08-09T10:06:00Z",
    });

    renderResults();
    const dismissButtons = await screen.findAllByRole("button", {
      name: "Dismiss",
    });
    await userEvent.click(dismissButtons[0]);

    expect(mockedClient.submitFeedback).toHaveBeenCalledWith("f-1", {
      action: "mute",
    });
    await waitFor(() => expect(dismissButtons[0]).toBeDisabled());
  });

  it("shows a visible error and leaves the row unchanged when feedback submission fails", async () => {
    mockedClient.submitFeedback.mockRejectedValue(new Error("boom"));

    renderResults();
    const acceptButtons = await screen.findAllByRole("button", {
      name: "Accept",
    });
    await userEvent.click(acceptButtons[0]);

    expect(
      await screen.findByText("Could not record feedback for this finding."),
    ).toBeInTheDocument();
    // Not falsely marked accepted — the row's actions stay enabled.
    expect(acceptButtons[0]).toBeEnabled();
  });

  it("Re-run Review triggers a rerun and calls the rerun endpoint for this review", async () => {
    mockedClient.rerunReview.mockResolvedValue({
      review_id: "rev-2",
      status: "queued",
      created_at: "2026-08-09T10:10:00Z",
      status_url: "/api/v1/reviews/rev-2",
    });

    renderResults();
    await userEvent.click(
      await screen.findByRole("button", { name: "Re-run Review" }),
    );

    await waitFor(() =>
      expect(mockedClient.rerunReview).toHaveBeenCalledWith("rev-1"),
    );
  });

  it("shows a visible error when findings fail to load", async () => {
    mockedClient.listReviewFindings.mockRejectedValue(new Error("boom"));

    renderResults();

    expect(
      await screen.findByText("Could not load findings."),
    ).toBeInTheDocument();
  });

  // General regression guard (same class of bug as RepositorySelector's
  // branch select): the Findings table also has a "Category" column
  // header, so — same reasoning as ReviewHistory's equivalent test —
  // this checks each <select>'s own DOM directly rather than a global
  // `getByText`, which would be ambiguous once findings are showing.
  it("every <select> ReviewResults renders has a visible label and at least one option (general regression guard)", async () => {
    mockedClient.getReviewDiff.mockResolvedValue(SAMPLE_DIFF);

    renderResults();
    await screen.findByText("config.py (1)");

    const selects = screen.getAllByRole("combobox");
    expect(selects.length).toBeGreaterThan(0);
    for (const select of selects) {
      expect(getSelectAccessibilityIssues(select as HTMLSelectElement)).toEqual([]);
    }
  });
});