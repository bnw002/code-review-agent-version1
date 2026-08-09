import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import * as reviewSocket from "../ws/reviewSocket";
import { ReviewProgress } from "./ReviewProgress";

vi.mock("../api/client");
vi.mock("../ws/reviewSocket", async (importOriginal) => ({
  ...(await importOriginal<typeof reviewSocket>()),
  subscribeToReview: vi.fn(),
}));

const mockedClient = vi.mocked(client);
const mockedSubscribe = vi.mocked(reviewSocket.subscribeToReview);

function renderProgress() {
  return render(
    <MemoryRouter initialEntries={["/repos/repo-1/reviews/rev-1"]}>
      <Routes>
        <Route
          path="/repos/:repositoryId/reviews/:reviewId"
          element={<ReviewProgress repositoryId="repo-1" reviewId="rev-1" />}
        />
        <Route
          path="/repos/:repositoryId/reviews/:reviewId/report"
          element={<div>Report placeholder</div>}
        />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.resetAllMocks();
  mockedSubscribe.mockReturnValue(() => {});
});

describe("ReviewProgress", () => {
  it("renders live progress while running and does not navigate away", async () => {
    mockedClient.getReviewStatus.mockResolvedValue({
      review_id: "rev-1",
      status: "running",
      progress: { stage: "security", completed_engines: 1, total_engines: 3 },
      findings_count: 0,
      started_at: "2026-08-09T10:00:00Z",
      completed_at: null,
    });

    renderProgress();

    expect(await screen.findByText("Running")).toBeInTheDocument();
    expect(
      await screen.findByText("security (1/3 engines)"),
    ).toBeInTheDocument();
    expect(screen.queryByText("Report placeholder")).not.toBeInTheDocument();
  });

  it("navigates to the report once the initial fetch reports completed", async () => {
    mockedClient.getReviewStatus.mockResolvedValue({
      review_id: "rev-1",
      status: "completed",
      progress: { stage: "done", completed_engines: 3, total_engines: 3 },
      findings_count: 5,
      started_at: "2026-08-09T10:00:00Z",
      completed_at: "2026-08-09T10:05:00Z",
    });

    renderProgress();

    expect(await screen.findByText("Report placeholder")).toBeInTheDocument();
  });

  it("navigates to the report on a partial outcome too, not only a clean completion (OQ-3)", async () => {
    mockedClient.getReviewStatus.mockRejectedValue(new Error("not yet"));
    let pushUpdate: ((update: reviewSocket.ReviewSocketEvent) => void) | undefined;
    mockedSubscribe.mockImplementation((_id, onUpdate) => {
      pushUpdate = onUpdate;
      return () => {};
    });

    renderProgress();
    await screen.findByText("Queued");

    pushUpdate?.({
      event: "completed",
      status: "partial_budget_exceeded",
      findings_count: 2,
    });

    expect(await screen.findByText("Report placeholder")).toBeInTheDocument();
  });

  it("shows a session-expired error and does not navigate on a 4401 close", async () => {
    mockedClient.getReviewStatus.mockRejectedValue(new Error("not yet"));
    mockedSubscribe.mockImplementation((_id, _onUpdate, onTerminalError) => {
      onTerminalError?.(4401);
      return () => {};
    });

    renderProgress();

    expect(await screen.findByRole("alert")).toHaveTextContent("Session expired");
    expect(screen.queryByText("Report placeholder")).not.toBeInTheDocument();
  });
});