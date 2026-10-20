import { expect, test } from "@playwright/test";

import { agreeToTerms, deleteMap } from "./helpers";

// Asking before personal information goes out (TECH_SPEC D62).
test("a topic with an email asks first; cancel keeps it, or send it without", async ({ page }) => {
  await agreeToTerms(page);
  await page.goto("/");
  const topic = page.getByLabel("Topic");
  await topic.fill("e2e: write to jo@example.com about fractions");
  await page.getByRole("button", { name: "Start", exact: true }).click();

  const dialog = page.getByRole("dialog", { name: "This looks like personal information" });
  await expect(dialog).toContainText("an email address");
  await expect(dialog).toContainText("e2e: write to [email] about fractions");
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText("Not sent. You can edit it and send it again.")).toBeVisible();
  await expect(topic).toHaveValue("e2e: write to jo@example.com about fractions");

  await page.getByRole("button", { name: "Start", exact: true }).click();
  await dialog.getByRole("button", { name: "Send without the email address" }).click();
  await expect(page).toHaveURL(/\/learn\//);
  const id = page.url().split("/learn/")[1];
  const map = await (await page.request.get(`/api/curricula/${id}`)).json();
  expect(map.topic).toBe("e2e: write to [email] about fractions");
  await deleteMap(page, id);
});
