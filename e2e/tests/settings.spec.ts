import { expect, test } from "@playwright/test";

import { deleteMap, startMap } from "./helpers";

test("the corner switch changes the theme at once, and it's remembered", async ({ page }) => {
  const id = await startMap(page, "e2e: how kites fly");

  await page.getByRole("button", { name: "Switch to dark mode" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

  // Settings belong to an account; an anonymous learner has only the corner switch.
  await expect(page.getByRole("button", { name: "Account settings" })).toHaveCount(0);

  await deleteMap(page, id);
});
