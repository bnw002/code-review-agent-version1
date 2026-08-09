import { expect, test } from "@playwright/test";

// Mocks every backend call via route interception (both HTTP and the
// WebSocket) rather than hitting a live backend — this environment has
// no real GitHub App installation or LLM provider credentials to drive
// an actual PR review end-to-end, so a genuine live run isn't
// executable here. This mirrors the same "zero live network calls"
// discipline the backend's own contract tests already use (respx-mocked
// HTTP, VCR-style GitHub fixtures) rather than skipping E2E coverage
// entirely. A staging environment with real GitHub/LLM credentials is
// the right place to additionally run this flow un-mocked.

const REPOSITORY_ID = "7c1e1111-1111-1111-1111-111111111111";
const REVIEW_ID = "a9f02222-2222-2222-2222-222222222222";
const FINDING_ID = "6b2c3333-3333-3333-3333-333333333333";

test("register -> trigger -> watch -> auto-navigate to report", async ({ page }) => {
  await page.route("**/api/v1/repositories*", async (route) => {
    await route.fulfill({
      json: {
        items: [
          {
            id: REPOSITORY_ID,
            owner: "acme",
            name: "widgets",
            default_branch: "main",
            installation_id: "inst-1",
            status: "active",
            languages: ["python"],
            created_at: "2026-01-01T00:00:00Z",
          },
        ],
      },
    });
  });
  await page.route(`**/api/v1/repositories/${REPOSITORY_ID}/branches`, (route) =>
    route.fulfill({ json: { items: ["main"] } }),
  );
  await page.route(`**/api/v1/repositories/${REPOSITORY_ID}/pull-requests*`, (route) =>
    route.fulfill({
      json: { items: [{ number: 101, title: "Fix retry backoff", author: "jdoe" }] },
    }),
  );
  await page.route("**/api/v1/reviews", (route) =>
    route.fulfill({
      status: 202,
      json: {
        review_id: REVIEW_ID,
        status: "queued",
        created_at: "2026-01-01T00:00:00Z",
        status_url: `/api/v1/reviews/${REVIEW_ID}`,
      },
    }),
  );
  // Dashboard's "Recent Reviews" list (CRA-P6b-02) fires as soon as a
  // repository is selected — distinct query-string request from the
  // exact-path POST trigger route above, so it needs its own mock, or
  // the request would hit real network and Dashboard would (correctly)
  // show its "Could not load recent reviews" error instead of this test
  // ever reaching the trigger step below.
  await page.route("**/api/v1/reviews?*", (route) =>
    route.fulfill({ json: { items: [], page: 1, page_size: 10, total: 0 } }),
  );
  await page.route(`**/api/v1/reviews/${REVIEW_ID}`, (route) =>
    route.fulfill({
      json: {
        review_id: REVIEW_ID,
        status: "completed",
        progress: { stage: "done", completed_engines: 1, total_engines: 1 },
        findings_count: 1,
        started_at: "2026-01-01T00:00:00Z",
        completed_at: "2026-01-01T00:05:00Z",
      },
    }),
  );
  await page.route(`**/api/v1/reviews/${REVIEW_ID}/findings*`, (route) =>
    route.fulfill({
      json: {
        items: [
          {
            finding_id: FINDING_ID,
            severity: "high",
            category: "security",
            message: "Hardcoded API key",
            file: "config.py",
            line_start: 41,
            line_end: 41,
            confidence: 0.94,
            suggested_patch: null,
            status: "open",
          },
        ],
        total: 1,
      },
    }),
  );
  // Reached once ReviewProgress auto-navigates here on completion
  // (Iteration 4) — previously unmocked because this flow used to stop
  // at the interactive FindingsBrowser view instead.
  await page.route(`**/api/v1/reviews/${REVIEW_ID}/report`, (route) =>
    route.fulfill({
      body: "# Review Report\n\n1 finding(s) across 1 file.",
      contentType: "text/markdown",
    }),
  );

  await page.routeWebSocket(`**/ws/reviews/${REVIEW_ID}*`, (ws) => {
    ws.send(
      JSON.stringify({
        event: "progress",
        stage: "security",
        completed: 0,
        total: 1,
      }),
    );
    ws.send(JSON.stringify({ event: "completed", findings_count: 1 }));
  });

  await page.goto("/");
  await page.getByLabel("Select a repository").selectOption({ label: "acme/widgets" });
  await page.getByRole("button", { name: /#101/ }).click();

  // Iteration 4: ReviewProgress now auto-navigates to the report once
  // the review reaches any terminal status, instead of staying on the
  // interactive Progress+FindingsBrowser view — this flow's endpoint is
  // therefore the report page, not an Accept/Reject interaction here
  // anymore. That interaction moves to `ReviewResults.tsx` (Iteration 5),
  // which is expected to gain its own e2e coverage once it supersedes
  // this route for the interactive view (see the UI Development Process
  // Report, Iteration 4's completion notes).
  await expect(page).toHaveURL(
    new RegExp(`/repos/${REPOSITORY_ID}/reviews/${REVIEW_ID}/report$`),
    { timeout: 10_000 },
  );
  await expect(page.getByText("Review Report")).toBeVisible();
  await expect(page.getByText(/Hardcoded API key/)).toBeVisible();
});