import { render, screen } from "@testing-library/react";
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

beforeEach(() => {
  vi.resetAllMocks();
  mockedSubscribe.mockReturnValue(() => {});
});

describe("ReviewProgress", () => {
  it("renders live progress while running", async () => {
    mockedClient.getReviewStatus.mockResolvedValue({
      review_id: "rev-1",
      status: "running",
      progress: { stage: "security", completed_engines: 1, total_engines: 3 },
      findings_count: 0,
      started_at: "2026-08-09T10:00:00Z",
      completed_at: null,
    });

    render(<ReviewProgress reviewId="rev-1" />);

    expect(await screen.findByText("Running")).toBeInTheDocument();
    expect(
      await screen.findByText("security (1/3 engines)"),
    ).toBeInTheDocument();
  });

  it("renders the real terminal status truthfully, including partial outcomes (not a fabricated 'completed')", async () => {
    mockedClient.getReviewStatus.mockRejectedValue(new Error("not yet"));
    let pushUpdate: ((update: reviewSocket.ReviewSocketEvent) => void) | undefined;
    mockedSubscribe.mockImplementation((_id, onUpdate) => {
      pushUpdate = onUpdate;
      return () => {};
    });

    render(<ReviewProgress reviewId="rev-1" />);
    await screen.findByText("Queued");

    pushUpdate?.({
      event: "completed",
      status: "partial_budget_exceeded",
      findings_count: 2,
    });

    expect(await screen.findByText("Partial (Budget Exceeded)")).toBeInTheDocument();
    expect(await screen.findByText("2 finding(s)")).toBeInTheDocument();
  });

  it("shows a session-expired error on a 4401 close", async () => {
    mockedClient.getReviewStatus.mockRejectedValue(new Error("not yet"));
    mockedSubscribe.mockImplementation((_id, _onUpdate, onTerminalError) => {
      onTerminalError?.(4401);
      return () => {};
    });

    render(<ReviewProgress reviewId="rev-1" />);

    expect(await screen.findByRole("alert")).toHaveTextContent("Session expired");
  });
});