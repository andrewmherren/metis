import { expect, test } from "@playwright/test";

import { deleteMap, startMap } from "./helpers";

test("the theme choice applies at once and is remembered", async ({ page }) => {
  const id = await startMap(page, "e2e: how kites fly");

  await page.getByRole("button", { name: /Settings/ }).click();
  await page.getByRole("radio", { name: "Dark" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

  await deleteMap(page, id);
});
