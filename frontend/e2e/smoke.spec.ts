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

test("register -> trigger -> watch -> accept/reject", async ({ page }) => {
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

  await expect(page).toHaveURL(new RegExp(`/repos/${REPOSITORY_ID}/reviews/${REVIEW_ID}$`));
  await expect(page.getByText("completed", { exact: true })).toBeVisible({
    timeout: 10_000,
  });

  const acceptButton = page.getByRole("button", { name: "Accept" });
  await expect(acceptButton).toBeEnabled();
  await acceptButton.click();
  await expect(acceptButton).toBeDisabled();
});