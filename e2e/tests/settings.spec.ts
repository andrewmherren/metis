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

test("a course's reviews can come all at once, with another daily limit", async ({ page }) => {
  const id = await startMap(page, "e2e: how bridges stand");

  await page.getByRole("button", { name: "⚙ Settings" }).click();
  const reviews = page.getByRole("radiogroup", { name: "Reviews" });
  await expect(reviews.getByRole("radio", { name: /Between lessons/ })).toBeChecked();
  await reviews.getByText("All at once").click();
  await expect(reviews.getByRole("radio", { name: /All at once/ })).toBeChecked(); // saved
  await page.getByRole("combobox", { name: /reviews a day/ }).selectOption("10");

  await page.reload();
  await page.getByRole("button", { name: "⚙ Settings" }).click();
  await expect(reviews.getByRole("radio", { name: /All at once/ })).toBeChecked();
  await expect(page.getByRole("combobox", { name: /reviews a day/ })).toHaveValue("10");

  await deleteMap(page, id);
});
