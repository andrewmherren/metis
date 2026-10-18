import { expect, type Page } from "@playwright/test";

// The fake grader scores by length: 12+ words is a strong answer (see backend fake_llm.py).
export const GOOD =
  "a long and thoughtful answer that clearly explains the idea in my own words here";

/** Create a map, wait for it to be drawn, start from the beginning. Returns its id. */
export async function startMap(page: Page, topic: string): Promise<string> {
  await page.goto("/");
  await page.getByLabel("Topic").fill(topic);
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
