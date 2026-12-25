import { readFileSync } from "node:fs";
import path from "node:path";

import { expect, type Locator, type Page } from "@playwright/test";

/** Ticket 070, shared by the phone and the desktop spec. */
export const fixture = (name: string) => path.resolve(process.cwd(), "e2e/fixtures", name);
/** Four coloured quarters, stored turned with EXIF direction 6; upright it is 800 x 600. */
export const SIDEWAYS = fixture("receipt-sideways.jpg");
export const PHOTO = fixture("receipt.jpg");
export const PDF = fixture("receipt.pdf");
const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/070");

const COLOURS = { red: [250, 0, 0], green: [0, 200, 0], blue: [0, 0, 250], yellow: [240, 220, 0] };
export const UPRIGHT = { corners: ["red", "green", "blue", "yellow"], wide: true };

/** What the picture on screen shows, clockwise from top left, read from its pixels. */
export async function seen(img: Locator) {
  await expect.poll(() => img.evaluate((el: HTMLImageElement) => el.complete && el.naturalWidth > 0)).toBe(true);
  return img.evaluate((el: HTMLImageElement, colours) => {
    const [w, h] = [el.naturalWidth, el.naturalHeight];
    const c = Object.assign(document.createElement("canvas"), { width: w, height: h });
    const ctx = c.getContext("2d")!;
    ctx.drawImage(el, 0, 0);
    const near = (x: number, y: number) => {
      const p = ctx.getImageData(x, y, 1, 1).data;
      const far = (rgb: number[]) => rgb.reduce((s, v, i) => s + Math.abs(v - p[i]), 0);
      return Object.entries(colours).sort((a, b) => far(a[1]) - far(b[1]))[0][0];
    };
    const [l, r, t, b] = [w >> 3, w - 1 - (w >> 3), h >> 3, h - 1 - (h >> 3)];
    return { corners: [near(l, t), near(r, t), near(r, b), near(l, b)], wide: w > h };
  }, COLOURS);
}

export interface Row {
  id: number;
  description: string;
  receipts: { id: string; kind: string; width: number | null; height: number | null }[];
}

export async function rowOf(page: Page, group: number, description: string): Promise<Row> {
  const body = (await (await page.request.get(`/api/groups/${group}/expenses/`)).json()) as { results: Row[] };
  return body.results.find((r) => r.description === description)!;
}

/** Holds back or breaks the uploads; the function it returns counts them. */
export async function onUpload(page: Page, act: (n: number) => "go" | "fail" | Promise<void>) {
  let n = 0;
  await page.route("**/receipts/", async (route) => {
    const what = await act(++n);
    if (what === "fail") await route.abort();
    else await route.continue();
  });
  return () => n;
}

export async function shots(page: Page, name: string) {
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    await page.screenshot({ path: path.join(SHOTS, `${name}-${colorScheme}.png`) });
  }
  await page.emulateMedia({ colorScheme: "light" });
}

/** Puts a file on the clipboard event or the drop event of an element, as a person would. */
export async function give(target: Locator, how: "paste" | "drop", file: string, type: string) {
  const data = readFileSync(file).toString("base64");
  await target.evaluate(
    (el, [kind, b64, mime]) => {
      const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
      const dt = new DataTransfer();
      dt.items.add(new File([bytes], "photo", { type: mime }));
      const init = { bubbles: true, cancelable: true };
      el.dispatchEvent(kind === "paste" ? new ClipboardEvent("paste", { ...init, clipboardData: dt }) : new DragEvent("drop", { ...init, dataTransfer: dt }));
    },
    [how, data, type],
  );
}
