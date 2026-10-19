// Renders the start page's brain (frontend BrainCanvas) as the sign-in pages' background,
// light and dark (TECH_SPEC D46). Needs the dev stack running (docker compose up -d); run:
//
//   docker compose --profile e2e run --rm --no-deps \
//     -v "$(pwd -W)/terraform/app/branding:/e2e/branding" e2e \
//     sh -c "npm ci --no-audit --no-fund >/dev/null && node branding/render.mjs"
//
// Motion is reduced, so the brain holds still and renders the same each time.
import { chromium } from "@playwright/test";

const APP = process.env.APP_URL ?? "http://frontend:5173/";

const browser = await chromium.launch();
for (const scheme of ["light", "dark"]) {
  const page = await browser.newPage({
    viewport: { width: 1600, height: 1000 },
    colorScheme: scheme,
    reducedMotion: "reduce",
  });
  await page.goto(APP);
  await page.waitForSelector("canvas.brain");
  // Only the brain, filling the page and faded, so the sign-in form reads clearly over it.
  await page.addStyleTag({
    content: `
      body * { visibility: hidden; }
      canvas.brain {
        visibility: visible; position: fixed; inset: 0;
        width: 100vw !important; height: 100vh !important; margin: 0; opacity: 0.8;
      }`,
  });
  await page.waitForTimeout(1500);
  await page.screenshot({ path: `branding/background-${scheme}.png` });
  await page.close();
}
await browser.close();
