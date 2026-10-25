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
  const banner = page.getByRole("status").filter({ hasText: "probably updating" });
  await expect(banner).toBeVisible();
  await expect(page.getByText("(Fake) Nicely explained")).toBeVisible({ timeout: 20_000 });
  await expect(banner).toBeHidden();
  expect(refused).toBe(2); // refused once, then sent again

  await deleteMap(page, id);
});

test("a dropped connection isn't called an update, and an answer that arrived shows", async ({
  page,
}) => {
  const id = await startMap(page, "e2e: dropped");
  // The answer reaches the app, but the connection drops before the reply comes back.
  let dropping: Promise<void> | undefined;
  await page.route("**/api/lessons/*/reply", (route) => {
    if (dropping) return route.continue();
    dropping = route.fetch().then(() => route.abort("connectionreset"));
    return dropping;
  });

  const box = page.getByLabel("Your answer");
  await box.fill(GOOD);
  await box.press("Enter");
  // Check what the app shows once the connection has dropped. Without this wait the checks
  // below can pass first, and the test end while the reply is still in flight.
  await expect.poll(() => dropping !== undefined).toBe(true);
  await dropping;
  await expect(page.getByText(GOOD)).toBeVisible({ timeout: 15_000 }); // it did arrive
  await expect(page.getByLabel("Your answer")).toHaveValue(""); // so it's not a draft
  await expect(page.getByText("probably updating")).toHaveCount(0); // the app was up
  await expect(page.getByText(/updated while/)).toHaveCount(0);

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
