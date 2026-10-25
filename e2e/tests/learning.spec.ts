import { expect, test } from "@playwright/test";

import { deleteMap, GOOD, send, startMap } from "./helpers";

test("a learner draws a map, learns an idea to 100% and moves on", async ({ page }) => {
  const id = await startMap(page, "e2e: how bread rises");

  await expect(page.locator(".map-fact-label", { hasText: "Up next" })).toBeVisible();
  const next = page.locator("form").getByRole("button", { name: "Next lesson →" });
  await expect(next).toBeDisabled();

  await send(page, GOOD);
  await send(page, GOOD);
  await expect(page.getByText("Your understanding: 100%")).toBeVisible();
  await expect(next).toBeEnabled();

  // At 100% the tutor waits for a choice instead of asking again (TECH_SPEC D34).
  const more = page.getByRole("button", { name: "More questions" });
  await expect(more).toBeVisible();
  await expect(page.getByRole("tab", { name: "Answer" })).toBeDisabled();
  await more.click();
  await expect(page.getByRole("tab", { name: "Answer" })).toHaveAttribute("aria-selected", "true");
  await expect(more).toHaveCount(0);

  const firstTitle = await page.getByRole("heading", { level: 1 }).textContent();
  await next.click();
  await expect(page.getByRole("heading", { level: 1 })).not.toHaveText(firstTitle ?? "");
  await expect(page.getByText("Learning load")).toBeVisible();

  await deleteMap(page, id);
});

test("asking a question tucks the tutor's question aside until the learner answers", async ({
  page,
}) => {
  const id = await startMap(page, "e2e: how tides work");

  await page.getByRole("tab", { name: "Ask a question" }).click();
  const waiting = page.getByRole("button", { name: /The tutor's question is waiting/ });
  await expect(waiting).toBeVisible();
  await send(page, "What does this word mean?");
  await expect(page.getByText("Your question")).toBeVisible();

  await waiting.click(); // back to answering: the question returns at the end
  await expect(page.getByRole("tab", { name: "Answer" })).toHaveAttribute("aria-selected", "true");
  await expect(page.locator(".bubble").last()).toContainText("In your own words");

  await deleteMap(page, id);
});

test("a quick check can be asked about, and its lesson reviewed", async ({ page }) => {
  const id = await startMap(page, "e2e: how tides start");
  // A later idea: the tutor checks what it builds on first, with a single quick question.
  await page.locator(".map-panel").getByRole("button", { name: /^Key terms in/ }).click();
  await expect(page.locator(".lesson .eyebrow")).toHaveText("A quick question first", {
    timeout: 15_000,
  });

  await page.getByRole("tab", { name: "Ask a question" }).click();
  await send(page, "What does this word mean?");
  await expect(page.getByText("Your question")).toBeVisible();
  await page.getByRole("tab", { name: "Answer" }).click();
  await expect(page.getByLabel("Your answer")).toBeEnabled(); // the check still waits

  // Never taught here (the probe comes first), so reviewing writes the lesson now (D68).
  await page.getByRole("button", { name: "Review the lesson" }).click();
  await expect(page.locator(".lesson .explanation")).toContainText("(Fake lesson)");
  await expect(page.getByRole("button", { name: "Review the lesson" })).toHaveCount(0);

  await deleteMap(page, id);
});

// Lessons cite the sources they were written from (TECH_SPEC D33; the fake "searches").
test("a lesson cites its sources inline and lists them", async ({ page }) => {
  const id = await startMap(page, "e2e: how rainbows form");

  await expect(page.locator(".explanation sup.cite a")).toHaveText("1");
  await page.getByRole("button", { name: /Sources \(1\)/ }).click();
  await expect(page.getByRole("dialog", { name: "Sources" }).getByRole("link")).toHaveCount(1);

  await deleteMap(page, id);
});

// The fake web search fails for this topic (TECH_SPEC D88): the lesson comes anyway.
test("when the web search fails, the lesson still comes, and Sources says so", async ({
  page,
}) => {
  const id = await startMap(page, "e2e: web search fails");
  await expect(page.locator(".explanation")).toBeVisible(); // written without sources
  const sources = page.getByRole("button", { name: "Sources (none)" });
  await expect(sources).toHaveClass(/sources-failed/);
  await sources.click();
  await expect(page.getByText("Couldn't look up sources this time.")).toBeVisible();

  await deleteMap(page, id);
});

test("after the level changes, the open lesson offers to be rewritten at it", async ({ page }) => {
  const id = await startMap(page, "e2e: why the sky is blue");
  await page.getByRole("button", { name: "⚙ Settings" }).click();
  const depth = page.getByRole("radiogroup", { name: "Lesson depth" });
  await depth.getByText("Hard", { exact: true }).click();
  await expect(page.getByText("This lesson was written at Medium.")).toBeVisible();

  await page.getByRole("button", { name: "Rewrite it at Hard" }).click();
  await expect(page.getByText("Lesson rewritten at Hard")).toBeVisible();
  await expect(page.getByText("This lesson was written at")).toHaveCount(0);

  await deleteMap(page, id);
});


test("the course advisor answers and points to an idea on the map", async ({ page }) => {
  const id = await startMap(page, "e2e: how kites fly");
  await page.getByRole("button", { name: "💬 Ask about this course" }).click();
  const box = page.getByRole("textbox", { name: "Your question about the course" });
  await box.fill("Where does this lead?");
  await box.press("Enter");
  await expect(page.getByText("(Fake advice) Here's how that fits the course.")).toBeVisible();

  await page.locator(".advisor-links button").first().click();
  await expect(page.getByRole("button", { name: "💬 Ask about this course" })).toBeVisible();

  await deleteMap(page, id);
});
