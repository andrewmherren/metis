import { expect, type Page } from "@playwright/test";

// The fake grader scores by length: 12+ words is a strong answer (see backend fake_llm.py).
export const GOOD =
  "a long and thoughtful answer that clearly explains the idea in my own words here";

/** Agree to the current terms through the API (TECH_SPEC D67), which makes a visitor an
 * anonymous learner: for tests that then use the API directly. Tests that start from the
 * home page tick its box instead (startMap), and legal.spec.ts covers the screens. */
export async function agreeToTerms(page: Page): Promise<void> {
  const documents: { kind: string; version: string; requires_agreement: boolean }[] = await (
    await page.request.get("/api/legal")
  ).json();
  const versions = Object.fromEntries(
    documents.filter((d) => d.requires_agreement).map((d) => [d.kind, d.version]),
  );
  const response = await page.request.post("/api/agreements", { data: { versions } });
  expect(response.ok()).toBe(true);
}

/** Create a map, wait for it to be drawn, start from the beginning. Returns its id. */
export async function startMap(page: Page, topic: string): Promise<string> {
  await page.goto("/");
  await page.getByLabel("Topic").fill(topic);
  await page.getByRole("checkbox", { name: /I agree to the/ }).check(); // a new visitor
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page.getByRole("button", { name: "Start from the beginning" })).toBeVisible({
    timeout: 30_000, // the fake model streams the map in over a few seconds
  });
  const id = page.url().split("/learn/")[1];
  await page.getByRole("button", { name: "Start from the beginning" }).click();
  await expect(page.getByLabel("Your answer")).toBeVisible();
  return id;
}

export async function send(page: Page, text: string): Promise<void> {
  const box = page.getByRole("textbox", { name: /Your (answer|question)/ });
  await box.fill(text);
  await box.press("Enter");
  await expect(box).toBeEnabled(); // the tutor has replied
}

export async function deleteMap(page: Page, id: string): Promise<void> {
  await page.request.delete(`/api/curricula/${id}`);
}
