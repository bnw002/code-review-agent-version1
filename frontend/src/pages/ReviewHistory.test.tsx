import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import type { Repository } from "../api/schema";
import { getSelectAccessibilityIssues } from "../testUtils/formAccessibility";
import { ReviewHistory } from "./ReviewHistory";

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

function renderHistory() {
  return render(
    <MemoryRouter initialEntries={["/history"]}>
      <Routes>
        <Route path="/history" element={<ReviewHistory />} />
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
  mockedClient.listRepositories.mockResolvedValue([REPO]);
});

describe("ReviewHistory", () => {
  it("prompts to select a repository before showing history", async () => {
    renderHistory();

    expect(
      await screen.findByText("Select a repository to view its review history."),
    ).toBeInTheDocument();
    expect(mockedClient.listReviews).not.toHaveBeenCalled();
  });

  it("shows a visible error, not an empty selector, when repositories fail to load", async () => {
    mockedClient.listRepositories.mockRejectedValue(new Error("boom"));

    renderHistory();

    expect(
      await screen.findByText("Could not load repositories."),
    ).toBeInTheDocument();
  });

  it("lists reviews with repository/date/status columns and links to the report route", async () => {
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
      page_size: 20,
      total: 1,
    });

    const user = userEvent.setup();
    renderHistory();
    await user.selectOptions(
      await screen.findByLabelText("Select a repository"),
      "repo-1",
    );

    expect(await screen.findByText("PR#42")).toBeInTheDocument();
    // `getByText` alone would also match the repository/status <option>
    // elements in the selectors above — scope to the table cells.
    expect(screen.getByRole("cell", { name: "acme/widgets" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "Completed" })).toBeInTheDocument();
    const link = screen.getByRole("link", { name: "PR#42" });
    expect(link).toHaveAttribute(
      "href",
      "/repos/repo-1/reviews/rev-1/report",
    );
  });

  it("paginates: Next is disabled with no further pages, enabled and fetches page 2 when more exist", async () => {
    mockedClient.listReviews.mockImplementation(({ page }) =>
      Promise.resolve({
        items: [
          {
            review_id: `rev-page-${page}`,
            status: "completed",
            target: `PR#${page}`,
            findings_count: 0,
            repository: "acme/widgets",
            started_at: "2026-08-09T10:00:00Z",
          },
        ],
        page: page ?? 1,
        page_size: 20,
        total: 25,
      }),
    );

    const user = userEvent.setup();
    renderHistory();
    await user.selectOptions(
      await screen.findByLabelText("Select a repository"),
      "repo-1",
    );

    expect(await screen.findByText("PR#1")).toBeInTheDocument();
    const nextButton = screen.getByRole("button", { name: "Next" });
    expect(nextButton).toBeEnabled();
    expect(screen.getByRole("button", { name: "Previous" })).toBeDisabled();

    await user.click(nextButton);

    expect(await screen.findByText("PR#2")).toBeInTheDocument();
    expect(mockedClient.listReviews).toHaveBeenLastCalledWith({
      repositoryId: "repo-1",
      status: undefined,
      page: 2,
      pageSize: 20,
    });
  });

  it("shows a visible error when history fails to load", async () => {
    mockedClient.listReviews.mockRejectedValue(new Error("boom"));

    const user = userEvent.setup();
    renderHistory();
    await user.selectOptions(
      await screen.findByLabelText("Select a repository"),
      "repo-1",
    );

    expect(
      await screen.findByText("Could not load review history."),
    ).toBeInTheDocument();
  });

  // General regression guard (same class of bug as RepositorySelector's
  // branch select): this screen's table also has "Repository" and
  // "Status" column headers, so the check below deliberately inspects
  // each <select>'s own DOM (via getSelectAccessibilityIssues) rather
  // than a global `getByText`, which would be ambiguous once the table
  // is showing (see the comment at the "lists reviews..." test above).
  it("every <select> ReviewHistory renders has a visible label and at least one option (general regression guard)", async () => {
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
      page_size: 20,
      total: 1,
    });

    const user = userEvent.setup();
    renderHistory();
    await user.selectOptions(
      await screen.findByLabelText("Select a repository"),
      "repo-1",
    );
    await screen.findByText("PR#42"); // table (with its own Repository/Status headers) is now showing

    const selects = screen.getAllByRole("combobox");
    expect(selects.length).toBeGreaterThan(0);
    for (const select of selects) {
      expect(getSelectAccessibilityIssues(select as HTMLSelectElement)).toEqual([]);
    }
  });
});