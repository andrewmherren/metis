// Renders the start page's brain (BrainCanvas) as the header image for the app's emails
// (TECH_SPEC D74): frontend/public/email/brain.jpg, served from the site so emails link to it
// rather than carrying it. Needs the dev stack running (docker compose up -d); run:
//
//   docker compose --profile e2e run --rm --no-deps -v "$(pwd -W)/frontend:/e2e/frontend" e2e \
//     sh -c "npm ci --no-audit --no-fund >/dev/null && node frontend/scripts/render-email-image.mjs"
//
// Light only (most mail apps show a light page), motion reduced so it's the same each time,
// at twice the size it's shown so it's sharp on high-density screens.
import { chromium } from "@playwright/test";

const APP = process.env.APP_URL ?? "http://frontend:5173/";
const EMAIL_BACKGROUND = "#f6f5f1"; // the app's --bg, and the email's (app/accounts/emails.py)

const browser = await chromium.launch();
const page = await browser.newPage({
  viewport: { width: 1000, height: 700 },
  deviceScaleFactor: 2,
  colorScheme: "light",
  reducedMotion: "reduce",
});
await page.goto(APP);
const brain = page.locator("canvas.brain");
await brain.waitFor();
await page.addStyleTag({ content: `html, body { background: ${EMAIL_BACKGROUND} !important; }` });
await page.waitForTimeout(1500);
await brain.screenshot({ path: "frontend/public/email/brain.jpg", type: "jpeg", quality: 85 });
await browser.close();
