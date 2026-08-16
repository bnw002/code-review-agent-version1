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

test("register -> trigger -> watch -> inspect diff -> accept", async ({ page }) => {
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
      json: {
        items: [
          {
            number: 101,
            title: "Fix retry backoff",
            author: "jdoe",
            branch: "fix/retry-backoff",
          },
        ],
      },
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
  // Dashboard's "Recent Reviews" (CRA-P6b-02) and History's own list
  // (CRA-P6b-03) both call this same query-string endpoint — a distinct
  // route from the exact-path POST trigger route above. One static
  // fixture serves both call sites: Dashboard's call fires before the
  // trigger below even happens (so this is a harmless simplification,
  // not a causally-accurate replay), and it's the exact fixture History
  // asserts against later in this same test.
  await page.route("**/api/v1/reviews?*", (route) =>
    route.fulfill({
      json: {
        items: [
          {
            review_id: REVIEW_ID,
            status: "completed",
            target: "PR#101",
            findings_count: 1,
            repository: "acme/widgets",
            started_at: "2026-01-01T00:00:00Z",
          },
        ],
        page: 1,
        page_size: 20,
        total: 1,
      },
    }),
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
  // Code panel's diff fetch (Iteration 5) once "config.py" is selected
  // in the Files panel — hunk starts the new-file side at line 41 so it
  // lines up with the finding's own line_start, matching the component
  // test's convention for the same reason (ReviewResults.test.tsx).
  await page.route(
    `**/api/v1/reviews/${REVIEW_ID}/files/config.py/diff`,
    (route) =>
      route.fulfill({
        body: [
          "diff --git a/config.py b/config.py",
          "index 111..222 100644",
          "--- a/config.py",
          "+++ b/config.py",
          "@@ -41,1 +41,1 @@",
          '-API_KEY = "old"',
          '+API_KEY = "hardcoded-value"',
          "",
        ].join("\n"),
        contentType: "text/x-diff",
      }),
  );

  await page.route(`**/api/v1/findings/${FINDING_ID}/feedback`, (route) =>
    route.fulfill({
      status: 201,
      json: {
        feedback_id: "d41a4444-4444-4444-4444-444444444444",
        finding_id: FINDING_ID,
        action: "accept",
        recorded_at: "2026-01-01T00:06:00Z",
      },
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

  // Iteration 5: ReviewResults now lives at the base review route itself
  // — no navigation away on completion (that was Iteration 4's first
  // attempt, corrected once ReviewResults existed to show everything in
  // place; see the UI Development Process Report, Iteration 5).
  await expect(page).toHaveURL(
    new RegExp(`/repos/${REPOSITORY_ID}/reviews/${REVIEW_ID}$`),
  );
  await expect(page.getByText("Completed")).toBeVisible({ timeout: 10_000 });

  await page.getByRole("button", { name: "config.py (1)" }).click();
  await expect(
    page.getByText('API_KEY = "hardcoded-value"', { exact: false }),
  ).toBeVisible();

  const acceptButton = page.getByRole("button", { name: "Accept" });
  await expect(acceptButton).toBeEnabled();
  await acceptButton.click();
  await expect(acceptButton).toBeDisabled();

  // Iteration 6: History is reachable from any screen via the nav bar,
  // owns its own repository selector (same reason as Dashboard's Recent
  // Reviews — GET /reviews has no cross-repository mode), and links each
  // row to the full report, not back to this interactive view.
  await page.getByRole("link", { name: "History" }).click();
  await expect(page).toHaveURL(/\/history$/);
  await page.getByLabel("Select a repository").selectOption({ label: "acme/widgets" });
  await expect(page.getByRole("cell", { name: "acme/widgets" })).toBeVisible();
  await expect(
    page.getByRole("link", { name: "PR#101" }),
  ).toHaveAttribute("href", `/repos/${REPOSITORY_ID}/reviews/${REVIEW_ID}/report`);
});