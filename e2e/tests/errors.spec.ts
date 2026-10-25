import { expect, test } from "@playwright/test";

// An error nothing caught is reported to the API (TECH_SPEC D87).
test("an error in the page is reported, with the page's path", async ({ page }) => {
  await page.goto("/legal");
  const reported = page.waitForRequest("**/api/client-errors");
  await page.evaluate(() => {
    setTimeout(() => {
      throw new Error("e2e: a test error");
    });
  });
  const request = await reported;
  expect(request.postDataJSON()).toMatchObject({
    kind: "error",
    message: expect.stringContaining("e2e: a test error"),
    page: "/legal",
  });
  expect((await request.response())?.status()).toBe(204);
});
