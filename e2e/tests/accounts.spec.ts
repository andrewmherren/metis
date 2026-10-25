import { expect, test } from "@playwright/test";

import { agreeToTerms, deleteMap } from "./helpers";

// Anonymous learners may make two maps (TECH_SPEC D27); the third asks them to sign up.
test("an anonymous learner is asked to create an account for a third map", async ({ page }) => {
  await agreeToTerms(page);
  const made: string[] = [];
  for (const topic of ["e2e: one", "e2e: two"]) {
    const response = await page.request.post("/api/curricula", { data: { topic } });
    expect(response.ok()).toBe(true);
    made.push((await response.json()).id);
  }

  await page.goto("/");
  await page.getByLabel("Topic").fill("e2e: three");
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page.getByText(/Create a free account to make more/)).toBeVisible();

  for (const id of made) await deleteMap(page, id);
});

// An invite's "Join" button opens sign-up; with sign-in off (here) it's the start page.
test("an invite's join link lands somewhere useful even without sign-in", async ({ page }) => {
  await page.goto("/join?email=friend%40example.test");
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByLabel("Topic")).toBeVisible();
});
