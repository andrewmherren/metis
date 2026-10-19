import { expect, test } from "@playwright/test";

import { deleteMap, GOOD, startMap } from "./helpers";

// Deploys and drafts (TECH_SPEC D66).
test("during an update, an answer waits with a banner and goes once the app is back", async ({
  page,
}) => {
  const id = await startMap(page, "e2e: updating");

  // The proxy's answer while the API restarts, once; health fails until it's back.
  let refused = 0;
  await page.route("**/api/lessons/*/reply", (route) => {
    if (refused++ === 0) {
      return route.fulfill({
        status: 503,
        contentType: "application/json",
        body: JSON.stringify({ detail: "The app is updating.", code: "updating" }),
      });
    }
    return route.continue();
  });
  let healthChecks = 0;
  await page.route("**/api/health", (route) =>
    healthChecks++ < 1 ? route.fulfill({ status: 503, body: "" }) : route.continue(),
  );

  const box = page.getByLabel("Your answer");
  await box.fill(GOOD);
  await box.press("Enter");
  await expect(page.getByRole("status").filter({ hasText: "is updating" })).toBeVisible();
  await expect(page.getByText("(Fake) Nicely explained")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole("status").filter({ hasText: "is updating" })).toBeHidden();
  expect(refused).toBe(2); // refused once, then sent again

  await deleteMap(page, id);
});

test("what's typed but not sent survives a reload, and is gone once sent", async ({ page }) => {
  const id = await startMap(page, "e2e: drafts");
  const box = page.getByLabel("Your answer");
  await box.fill("half an answer");
  await page.waitForTimeout(600); // saved after typing pauses
  await page.reload();
  await expect(page.getByLabel("Your answer")).toHaveValue("half an answer");

  await page.getByLabel("Your answer").fill(GOOD);
  await page.getByLabel("Your answer").press("Enter");
  await expect(page.getByLabel("Your answer")).toBeEnabled();
  await page.reload();
  await expect(page.getByLabel("Your answer")).toHaveValue("");

  await deleteMap(page, id);
});
