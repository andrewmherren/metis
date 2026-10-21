import { expect, type Page, test } from "@playwright/test";

import { deleteMap, GOOD, startMap } from "./helpers";

// The terms, privacy policy and agreeing to them (TECH_SPEC D67), through the screens.

test("a visitor agrees to the terms before their first map", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Topic").fill("e2e: agreeing");
  const start = page.getByRole("button", { name: "Start", exact: true });
  await expect(start).toBeDisabled(); // not until they agree
  const box = page.getByRole("checkbox", { name: /I agree to the/ });
  await box.check();

  // Reading a document opens it over the page, and Back returns to the box as it was.
  await page.getByRole("link", { name: "Terms of Service" }).click();
  const reader = page.getByRole("dialog");
  await expect(reader.getByRole("heading", { level: 1, name: "Terms of Service" })).toBeVisible();
  await reader.getByRole("link", { name: "Privacy Policy" }).first().click();
  await expect(reader.getByRole("heading", { level: 1, name: "Privacy Policy" })).toBeVisible();
  await reader.getByRole("button", { name: "← Back" }).click();
  await expect(reader.getByRole("heading", { level: 1, name: "Terms of Service" })).toBeVisible();
  await reader.getByRole("button", { name: "Back to the agreement" }).click();
  await expect(reader).toBeHidden();
  await expect(box).toBeChecked();

  await start.click();
  await expect(page.getByRole("button", { name: "Start from the beginning" })).toBeVisible({
    timeout: 30_000,
  });
  const id = page.url().split("/learn/")[1];

  const agreed = await (await page.request.get("/api/me/agreements")).json();
  expect(agreed.map((a: { document: string }) => a.document).sort()).toEqual([
    "privacy",
    "terms",
  ]);
  await deleteMap(page, id);
});

test("anyone can read the documents, and they link to each other", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("contentinfo").getByRole("link", { name: "Privacy" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Privacy Policy" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "What we keep" })).toBeVisible();

  await page.getByRole("link", { name: "Terms of Service" }).first().click();
  await expect(page.getByRole("heading", { level: 1, name: "Terms of Service" })).toBeVisible();
  await expect(page.getByText("Liminal Spark LLC").first()).toBeVisible();
  await page.getByRole("link", { name: "← Back" }).click(); // to where they came from
  await expect(page.getByRole("heading", { level: 1, name: "Privacy Policy" })).toBeVisible();

  await page.goto("/legal/terms"); // arriving here directly: back means the list
  await page.getByRole("link", { name: "← Terms and privacy" }).click();
  await expect(page.getByRole("link", { name: "Sub-processors" })).toBeVisible();
});

test("when the terms change mid-lesson, the app asks again and carries on", async ({ page }) => {
  const id = await startMap(page, "e2e: terms changed");

  // The terms change on the server: a request is refused, and the learner now has them to
  // agree to. (Stubbed: the documents only change with a deploy.)
  const terms = await currentTerms(page);
  let changed = true;
  await page.route("**/api/me", async (route) => {
    const me = await (await route.fetch()).json();
    await route.fulfill({ json: changed ? { ...me, agreements_needed: [terms] } : me });
  });
  await page.route("**/api/lessons/*/reply", (route) =>
    changed
      ? route.fulfill({
          status: 403,
          json: { detail: "Please agree to the updated terms.", code: "agreement_needed" },
        })
      : route.continue(),
  );
  page.on("request", (request) => {
    if (request.method() === "POST" && request.url().endsWith("/api/agreements")) {
      changed = false; // the real API records it
    }
  });

  const answer = page.getByLabel("Your answer");
  await answer.fill(GOOD);
  await answer.press("Enter");
  await expect(page.getByRole("heading", { name: "We've updated our terms" })).toBeVisible();
  await expect(page.getByLabel("Your answer")).toBeHidden(); // the lesson waits

  const agree = page.getByRole("button", { name: "Agree and continue" });
  await expect(agree).toBeDisabled();
  await page.getByRole("checkbox", { name: /I've read and agree/ }).check();
  await agree.click();
  await expect(page.getByLabel("Your answer")).toBeVisible(); // back to the lesson
  await expect(page.getByLabel("Your answer")).toHaveValue(GOOD); // the draft survived

  const history = await (await page.request.get("/api/me/agreements")).json();
  expect(history[0]).toMatchObject({ document: "terms", context: "update" });
  await deleteMap(page, id);
});

async function currentTerms(page: Page) {
  const documents: { kind: string; title: string; version: string }[] = await (
    await page.request.get("/api/legal")
  ).json();
  const terms = documents.find((d) => d.kind === "terms");
  if (!terms) throw new Error("no terms");
  return { kind: terms.kind, title: terms.title, version: terms.version };
}
