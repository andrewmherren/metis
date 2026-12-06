import { expect, test } from "@playwright/test";

test("with sign-in off, anyone can send feedback, choosing how much context goes with it", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /Feedback/ }).click();
  await expect(page.getByRole("radio", { name: "Anonymous" })).toHaveAttribute(
    "aria-checked",
    "true",
  ); // the default

  await page.getByLabel("Tell us what we did well or could improve").fill("e2e: the map is lovely");
  await page.getByRole("radio", { name: "None" }).click();
  await expect(page.getByText("Just your note and which screen you sent it from.")).toBeVisible();
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText("Thanks! We read every note.")).toBeVisible();
});
