// Ticket 085: the pictures of the landing page, taken from the demo itself. Not a test and not in `make e2e`: run
// `make landing-shots` after the look of these screens changes, and commit frontend/public/landing/.
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";

import type { Page } from "@playwright/test";

import { served, startDemo } from "./demo";
import { expect, test } from "./fixtures";
import { resetFixture } from "./helpers";

const folder = path.resolve(process.cwd(), "public/landing");
const SIZE = { width: 390, height: 700 };

/** PNG → WebP in the browser, so that no picture library is needed. */
async function webp(page: Page, png: Buffer, quality = 0.82): Promise<Buffer> {
  const url = await page.evaluate(
    async ([data, q]) => {
      const image = new Image();
      image.src = `data:image/png;base64,${data}`;
      await image.decode();
      const canvas = document.createElement("canvas");
      canvas.width = image.naturalWidth;
      canvas.height = image.naturalHeight;
      canvas.getContext("2d")!.drawImage(image, 0, 0);
      return canvas.toDataURL("image/webp", q as number);
    },
    [png.toString("base64"), quality] as const,
  );
  return Buffer.from(url.split(",")[1], "base64");
}

test.use({ deviceScaleFactor: 2, viewport: SIZE });

test("pictures", async ({ page, browser }) => {
  test.setTimeout(180_000);
  mkdirSync(folder, { recursive: true });
  resetFixture();
  const tool = await browser.newPage();
  const home = await startDemo(page);
  // The line on top belongs to the demo, not to the app.
  const hideBar = () => page.addStyleTag({ content: "[data-testid=demo-bar]{display:none!important}" });
  const take = async (name: string) => {
    await hideBar();
    await page.waitForLoadState("networkidle");
    for (const scheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      writeFileSync(path.join(folder, `${name}-${scheme}.webp`), await webp(tool, await page.screenshot()));
    }
    await page.emulateMedia({ colorScheme: "light" });
  };

  await expect(page.getByText("Food", { exact: false }).or(page.getByText("Corner")).first()).toBeVisible();
  await take("expenses");
  await page.getByLabel("Add expense").click();
  await page.getByLabel("In one line").fill("12.50 bakery");
  await page.getByLabel("In one line").press("Tab");
  await take("add");
  await page.goto(`${home}/insights`);
  await expect(page.getByText("Food and drink").first()).toBeVisible();
  // The figures, not the buttons above them.
  await page.getByText("Food and drink").first().evaluate((e) => window.scrollTo(0, e.getBoundingClientRect().top + window.scrollY - 90));
  await take("insights");
  await page.goto(served("/demo/groups"));
  await page.getByText("Lisbon").first().click();
  await expect(page.getByText(/today/i).first()).toBeVisible();
  await take("trip");
  await page.goto(`${page.url().replace(/\/expenses.*$/, "")}/balances`);
  await expect(page.getByText(/owes? /).first()).toBeVisible();
  await take("balances");

  // The picture a messenger shows for a link.
  const tokens = readFileSync(path.resolve(process.cwd(), "src/styles/tokens.css"), "utf8");
  const picture = readFileSync(path.join(folder, "expenses-light.webp")).toString("base64");
  await tool.setViewportSize({ width: 1200, height: 630 });
  await tool.goto(served("/privacy"));
  await tool.setContent(
    `<style>${tokens}
    @font-face{font-family:"Space Grotesk";font-weight:600;src:url("${served("/fonts/space-grotesk-latin-600-normal.woff2")}")}
    @font-face{font-family:"Inter";font-weight:400;src:url("${served("/fonts/inter-latin-400-normal.woff2")}")}
    body{margin:0;width:1200px;height:630px;overflow:hidden;display:grid;grid-template-columns:1fr 390px;gap:60px;padding:70px 80px 0;box-sizing:border-box;background:var(--surface-ground);color:var(--text);font:400 30px/1.4 var(--font-body)}
    b{display:flex;gap:16px;align-items:center;font:600 44px var(--font-heading);letter-spacing:-0.02em}
    h1{font:600 68px/1.1 var(--font-heading);margin:44px 0 24px;letter-spacing:-0.01em}
    p{margin:0;color:var(--text-muted)}
    img{width:390px;border-radius:36px 36px 0 0;border:1px solid var(--border)}</style>
    <div><b><img src="${served("/favicon.svg")}" style="width:60px;border:0;border-radius:0">sharelo</b>
    <h1>Share expenses without the arguing.</h1><p>Who paid, who owes whom, and where the money goes.</p></div>
    <img src="data:image/webp;base64,${picture}">`,
  );
  await tool.evaluate(() => document.fonts.ready);
  await tool.waitForLoadState("networkidle");
  await tool.screenshot({ path: path.join(folder, "preview.png"), scale: "css" });
});
