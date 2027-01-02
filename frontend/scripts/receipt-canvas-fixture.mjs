/**
 * Makes `backend/tests/fixtures/095_canvas.jpg`: an invented till receipt as the app sends it, through the real
 * `src/lib/receiptImage.ts` in Chromium. Run it by hand after a change of that file: `node scripts/receipt-canvas-fixture.mjs`.
 */
import { writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";
import { build } from "esbuild";

const here = (path) => fileURLToPath(new URL(path, import.meta.url));
const made = await build({ entryPoints: [here("../src/lib/receiptImage.ts")], bundle: true, write: false, format: "iife", globalName: "receiptImage" });
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const page = await browser.newPage();
await page.setContent("<p></p>");
await page.addScriptTag({ content: made.outputFiles[0].text });
const base64 = await page.evaluate(async () => {
  // What a phone's camera would give: larger than the app sends, as a PNG of a drawn receipt.
  const canvas = document.createElement("canvas");
  canvas.width = 1500;
  canvas.height = 2400;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#f4f1ea";
  ctx.fillRect(0, 0, 1500, 2400);
  ctx.fillStyle = "#222";
  ctx.font = "60px monospace";
  ["MERCATO ESEMPIO", "", "LATTE PS 1L      1,49", "PENNE 500G x2    2,10", "BASILICO         1,20", "DETERSIVO PIATTI 2,35", "", "TOTALE EUR       7,14"].forEach((line, n) => ctx.fillText(line, 120, 240 + n * 120));
  const file = await new Promise((done) => canvas.toBlob(done, "image/png"));
  const { blob } = await window.receiptImage.prepareReceipt(file);
  const bytes = new Uint8Array(await blob.arrayBuffer());
  let text = "";
  for (const b of bytes) text += String.fromCharCode(b);
  return btoa(text);
});
await browser.close();
writeFileSync(here("../../backend/tests/fixtures/095_canvas.jpg"), Buffer.from(base64, "base64"));
