import { expect, test } from "@playwright/test";

// Verifies the UI development plan's Definition of Done item — "three
// panels stack below tablet width" — against real computed layout, not
// just by reading `.results-layout`'s media query in app.css. Separate
// from smoke.spec.ts since it's testing a CSS concern, not the
// trigger→watch→accept user flow.

const REPOSITORY_ID = "7c1e1111-1111-1111-1111-111111111111";
const REVIEW_ID = "a9f05555-5555-5555-5555-555555555555";

test("Results three-panel layout stacks to a single column below tablet width", async ({
  page,
}) => {
  await page.route(`**/api/v1/reviews/${REVIEW_ID}`, (route) =>
    route.fulfill({
      json: {
        review_id: REVIEW_ID,
        status: "completed",
        progress: { stage: "done", completed_engines: 1, total_engines: 1 },
        findings_count: 0,
        started_at: "2026-01-01T00:00:00Z",
        completed_at: "2026-01-01T00:05:00Z",
      },
    }),
  );
  await page.route(`**/api/v1/reviews/${REVIEW_ID}/findings*`, (route) =>
    route.fulfill({ json: { items: [], total: 0 } }),
  );
  await page.routeWebSocket(`**/ws/reviews/${REVIEW_ID}*`, () => {});

  await page.goto(`/repos/${REPOSITORY_ID}/reviews/${REVIEW_ID}`);
  const layout = page.locator(".results-layout");
  await expect(layout).toBeVisible();

  await page.setViewportSize({ width: 1280, height: 800 });
  const desktopColumns = await layout.evaluate(
    (el) => getComputedStyle(el).gridTemplateColumns,
  );
  expect(desktopColumns.trim().split(/\s+/).length).toBeGreaterThan(1);

  await page.setViewportSize({ width: 600, height: 800 });
  const mobileColumns = await layout.evaluate(
    (el) => getComputedStyle(el).gridTemplateColumns,
  );
  expect(mobileColumns.trim().split(/\s+/).length).toBe(1);
});