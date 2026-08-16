import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import type { PullRequest, Repository } from "../api/schema";
import { getSelectAccessibilityIssues } from "../testUtils/formAccessibility";
import { RepositorySelector } from "./RepositorySelector";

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
});

describe("RepositorySelector", () => {
  it("populates the repository dropdown on success", async () => {
    mockedClient.listRepositories.mockResolvedValue([REPO]);
    mockedClient.listBranches.mockResolvedValue([]);
    mockedClient.listPullRequests.mockResolvedValue([]);

    render(<RepositorySelector />);

    expect(await screen.findByText("acme/widgets")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows a visible error, not a blank dropdown, when the repository list fails to load", async () => {
    mockedClient.listRepositories.mockRejectedValue(new Error("boom"));

    render(<RepositorySelector />);

    expect(
      await screen.findByText("Could not load repositories."),
    ).toBeInTheDocument();
  });

  it("calls onRepositoryChange when a repository is selected", async () => {
    mockedClient.listRepositories.mockResolvedValue([REPO]);
    mockedClient.listBranches.mockResolvedValue(["main"]);
    mockedClient.listPullRequests.mockResolvedValue([]);
    const onRepositoryChange = vi.fn();

    const user = userEvent.setup();
    render(<RepositorySelector onRepositoryChange={onRepositoryChange} />);
    await user.selectOptions(
      await screen.findByLabelText("Select a repository"),
      "repo-1",
    );

    expect(onRepositoryChange).toHaveBeenLastCalledWith("repo-1");
  });

  it("shows a visible error when the pull request list fails to load (§15: 'Pull request cannot be loaded')", async () => {
    mockedClient.listRepositories.mockResolvedValue([REPO]);
    mockedClient.listBranches.mockResolvedValue(["main"]);
    mockedClient.listPullRequests.mockRejectedValue(new Error("boom"));

    const user = userEvent.setup();
    render(<RepositorySelector />);
    await user.selectOptions(
      await screen.findByLabelText("Select a repository"),
      "repo-1",
    );

    expect(
      await screen.findByText("Pull request cannot be loaded."),
    ).toBeInTheDocument();
  });

  it("stays fail-open-to-empty for a branch list failure (not in §15's named list, unlike pull requests)", async () => {
    mockedClient.listRepositories.mockResolvedValue([REPO]);
    mockedClient.listBranches.mockRejectedValue(new Error("boom"));
    mockedClient.listPullRequests.mockResolvedValue([]);

    const user = userEvent.setup();
    render(<RepositorySelector />);
    await user.selectOptions(
      await screen.findByLabelText("Select a repository"),
      "repo-1",
    );

    expect(await screen.findByLabelText("Select a branch")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  // Regression coverage for a bug found by exercising the real running UI
  // against the real dev database: every repository in that database had
  // zero branches, and the branch <select> had no placeholder option and
  // no visible label, so it rendered as an empty, essentially invisible
  // control — indistinguishable from the field not existing at all.
  it("keeps the branch select discoverable (visible label + a real option) even when the repository has zero branches", async () => {
    mockedClient.listRepositories.mockResolvedValue([REPO]);
    mockedClient.listBranches.mockResolvedValue([]); // the exact condition that exposed the bug
    mockedClient.listPullRequests.mockResolvedValue([]);

    const user = userEvent.setup();
    render(<RepositorySelector />);
    await user.selectOptions(
      await screen.findByLabelText("Select a repository"),
      "repo-1",
    );

    const branchSelect = await screen.findByLabelText("Select a branch");
    expect(getSelectAccessibilityIssues(branchSelect as HTMLSelectElement)).toEqual([]);
    // "Branch" is the visible on-screen caption; sighted users must never
    // have to rely on the invisible aria-label alone to know what this
    // control is for.
    expect(screen.getByText("Branch")).toBeInTheDocument();
  });

  it("every <select> RepositorySelector renders has a visible label and at least one option (general regression guard)", async () => {
    mockedClient.listRepositories.mockResolvedValue([REPO]);
    mockedClient.listBranches.mockResolvedValue(["main"]);
    mockedClient.listPullRequests.mockResolvedValue([]);

    const user = userEvent.setup();
    render(<RepositorySelector />);
    await user.selectOptions(
      await screen.findByLabelText("Select a repository"),
      "repo-1",
    );

    const selects = await screen.findAllByRole("combobox");
    expect(selects.length).toBeGreaterThan(0);
    for (const select of selects) {
      expect(getSelectAccessibilityIssues(select as HTMLSelectElement)).toEqual([]);
    }
  });

  // Regression coverage for a second bug found in the branch selector,
  // reported after the visible-label fix above: the control was
  // discoverable but still functionally disconnected — selecting a
  // branch updated nothing else on screen. Traced to the backend never
  // exposing a PR's branch at all (app/tools/github/rest_client.py
  // discarded it); fixed end-to-end so the "Open pull requests" list now
  // actually filters by the selected branch.
  describe("branch filtering (PR list)", () => {
    const PR_ON_MAIN: PullRequest = {
      number: 1,
      title: "On main",
      author: "alice",
      branch: "main",
    };
    const PR_ON_FEATURE: PullRequest = {
      number: 2,
      title: "On feature/x",
      author: "bob",
      branch: "feature/x",
    };
    const PR_UNKNOWN_BRANCH: PullRequest = {
      number: 3,
      title: "Branch unknown",
      author: "carol",
      branch: null,
    };

    it("defaults to no filter (all open PRs visible, no branch pre-selected)", async () => {
      mockedClient.listRepositories.mockResolvedValue([REPO]);
      mockedClient.listBranches.mockResolvedValue(["main", "feature/x"]);
      mockedClient.listPullRequests.mockResolvedValue([PR_ON_MAIN, PR_ON_FEATURE]);

      const user = userEvent.setup();
      render(<RepositorySelector />);
      await user.selectOptions(
        await screen.findByLabelText("Select a repository"),
        "repo-1",
      );

      expect(await screen.findByText(/On main/)).toBeInTheDocument();
      expect(screen.getByText(/On feature\/x/)).toBeInTheDocument();
      expect(screen.getByLabelText("Select a branch")).toHaveValue("");
    });

    it("selecting a branch shows only PRs targeting it and hides the rest", async () => {
      mockedClient.listRepositories.mockResolvedValue([REPO]);
      mockedClient.listBranches.mockResolvedValue(["main", "feature/x"]);
      mockedClient.listPullRequests.mockResolvedValue([PR_ON_MAIN, PR_ON_FEATURE]);

      const user = userEvent.setup();
      render(<RepositorySelector />);
      await user.selectOptions(
        await screen.findByLabelText("Select a repository"),
        "repo-1",
      );
      await screen.findByText(/On main/);
      await user.selectOptions(screen.getByLabelText("Select a branch"), "main");

      expect(screen.getByText(/On main/)).toBeInTheDocument();
      expect(screen.queryByText(/On feature\/x/)).not.toBeInTheDocument();
    });

    it("keeps PRs with unknown branch data visible under any filter (never a false non-match)", async () => {
      mockedClient.listRepositories.mockResolvedValue([REPO]);
      mockedClient.listBranches.mockResolvedValue(["main"]);
      mockedClient.listPullRequests.mockResolvedValue([PR_ON_MAIN, PR_UNKNOWN_BRANCH]);

      const user = userEvent.setup();
      render(<RepositorySelector />);
      await user.selectOptions(
        await screen.findByLabelText("Select a repository"),
        "repo-1",
      );
      await screen.findByText(/On main/);
      await user.selectOptions(screen.getByLabelText("Select a branch"), "main");

      expect(screen.getByText(/On main/)).toBeInTheDocument();
      expect(screen.getByText(/Branch unknown/)).toBeInTheDocument();
    });

    it("shows an explanatory message, not a silent blank list, when no PRs target the selected branch", async () => {
      mockedClient.listRepositories.mockResolvedValue([REPO]);
      mockedClient.listBranches.mockResolvedValue(["main", "feature/x"]);
      mockedClient.listPullRequests.mockResolvedValue([PR_ON_MAIN]);

      const user = userEvent.setup();
      render(<RepositorySelector />);
      await user.selectOptions(
        await screen.findByLabelText("Select a repository"),
        "repo-1",
      );
      await screen.findByText(/On main/);
      await user.selectOptions(screen.getByLabelText("Select a branch"), "feature/x");

      expect(
        await screen.findByText("No open pull requests target the selected branch."),
      ).toBeInTheDocument();
      expect(screen.queryByText(/On main/)).not.toBeInTheDocument();
    });
  });
});