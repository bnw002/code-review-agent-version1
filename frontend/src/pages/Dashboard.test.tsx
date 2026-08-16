import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import type { Repository } from "../api/schema";
import { Dashboard } from "./Dashboard";

vi.mock("../api/client");

const mockedClient = vi.mocked(client);

const REPO: Repository = {
  id: "repo-1",
  owner: "acme",
  name: "widgets",
  default_branch: "main",
  installation_id: "inst-1",
  status: "active",
  languages: [],
  created_at: "2026-01-01T00:00:00Z",
};

beforeEach(() => {
  vi.resetAllMocks();
  mockedClient.listRepositories.mockResolvedValue([REPO]);
  mockedClient.listBranches.mockResolvedValue(["main"]);
  mockedClient.listPullRequests.mockResolvedValue([]);
});

function renderDashboard() {
  return render(
    <MemoryRouter initialEntries={["/"]}>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route
          path="/repos/:repositoryId/reviews/:reviewId"
          element={<div>Review progress placeholder</div>}
        />
      </Routes>
    </MemoryRouter>,
  );
}

describe("Dashboard", () => {
  it("prompts to select a repository before showing recent reviews", async () => {
    renderDashboard();

    expect(
      await screen.findByText(
        "Select a repository above to see its recent reviews.",
      ),
    ).toBeInTheDocument();
    expect(mockedClient.listReviews).not.toHaveBeenCalled();
  });

  it("loads recent reviews once a repository is selected", async () => {
    const user = userEvent.setup();
    mockedClient.listReviews.mockResolvedValue({
      items: [
        {
          review_id: "rev-1",
          status: "completed",
          target: "PR#42",
          findings_count: 3,
          repository: "acme/widgets",
          started_at: "2026-08-09T10:00:00Z",
        },
      ],
      page: 1,
      page_size: 10,
      total: 1,
    });

    renderDashboard();
    await user.selectOptions(
      await screen.findByLabelText("Select a repository"),
      "repo-1",
    );

    expect(await screen.findByText("PR#42")).toBeInTheDocument();
    expect(mockedClient.listReviews).toHaveBeenCalledWith({
      repositoryId: "repo-1",
      page: 1,
      pageSize: 10,
    });
  });

  it("shows a visible error, not a blank list, when recent reviews fail to load", async () => {
    const user = userEvent.setup();
    mockedClient.listReviews.mockRejectedValue(new Error("boom"));

    renderDashboard();
    await user.selectOptions(
      await screen.findByLabelText("Select a repository"),
      "repo-1",
    );

    expect(
      await screen.findByText("Could not load recent reviews."),
    ).toBeInTheDocument();
  });

  it("triggering a review from the selector navigates to its progress page", async () => {
    const user = userEvent.setup();
    mockedClient.listPullRequests.mockResolvedValue([
      { number: 42, title: "Fix the thing", author: "octocat", branch: "main" },
    ]);
    mockedClient.listReviews.mockResolvedValue({
      items: [],
      page: 1,
      page_size: 10,
      total: 0,
    });
    mockedClient.triggerReview.mockResolvedValue({
      review_id: "rev-new",
      status: "queued",
      created_at: "2026-08-09T10:00:00Z",
      status_url: "/api/v1/reviews/rev-new",
    });

    renderDashboard();
    await user.selectOptions(
      await screen.findByLabelText("Select a repository"),
      "repo-1",
    );
    await user.click(
      await screen.findByRole("button", { name: /#42 — Fix the thing/ }),
    );

    expect(
      await screen.findByText("Review progress placeholder"),
    ).toBeInTheDocument();
    expect(mockedClient.triggerReview).toHaveBeenCalledWith({
      repository_id: "repo-1",
      target: { type: "pull_request", pr_number: 42 },
    });
  });

  it("shows a visible error when a review cannot be started (UI dev prompt §15)", async () => {
    const user = userEvent.setup();
    mockedClient.listPullRequests.mockResolvedValue([
      { number: 42, title: "Fix the thing", author: "octocat", branch: "main" },
    ]);
    mockedClient.listReviews.mockResolvedValue({
      items: [],
      page: 1,
      page_size: 10,
      total: 0,
    });
    mockedClient.triggerReview.mockRejectedValue(new Error("boom"));

    renderDashboard();
    await user.selectOptions(
      await screen.findByLabelText("Select a repository"),
      "repo-1",
    );
    await user.click(
      await screen.findByRole("button", { name: /#42 — Fix the thing/ }),
    );

    expect(
      await screen.findByText("Review cannot be started. Please try again."),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("Review progress placeholder"),
    ).not.toBeInTheDocument();
  });
});