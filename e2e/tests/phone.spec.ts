import { expect, test } from "@playwright/test";

import { deleteMap, startMap } from "./helpers";

// On a phone the conversation has the screen; the map and course tools are in a drawer
// (TECH_SPEC D64).
test("on a phone, the chat comes first and the map waits in a drawer", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 780 });
  const id = await startMap(page, "e2e: phone");

  const bar = page.locator(".learn-bar");
  await expect(bar).toContainText("New idea");
  await expect(bar).toContainText("What e2e: phone is");
  const drawer = page.locator("#learn-side");
  await expect(drawer).toBeHidden(); // closed by default
  await expect(page.getByLabel("Your answer")).toBeVisible();

  await page.getByRole("button", { name: "Map and course tools" }).click();
  await expect(drawer).toBeVisible();
  await drawer.getByRole("button", { name: /^Key terms in e2e: phone/ }).click();
  await expect(drawer).toBeHidden(); // what was chosen happens in the conversation
  // It builds on the first idea, so the tutor checks that first (a probe).
  await expect(bar).toContainText("A quick question first");

  await deleteMap(page, id);
});
