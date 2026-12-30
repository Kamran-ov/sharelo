// Ticket 088: crossing 1024 px mounts the page again. A new panel or full-screen view must hold the layout while it is
// open, or it disappears with what was typed in it. Use Sheet, SidePanel or Dialog, or call `useHoldLayout`.
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";

const SRC = path.resolve(__dirname, "..", "src");

const OPENS = /aria-modal=|role="dialog"|createPortal\(/;
const HOLDS = /\buseHoldLayout\(/;

export const forgetsToHold = (text: string) => OPENS.test(text) && !HOLDS.test(text);

const files = readdirSync(SRC, { recursive: true, encoding: "utf8" }).filter((f) => f.endsWith(".tsx") && !f.endsWith(".test.tsx"));

test("every panel or full-screen view holds the layout", () => {
  const sources = files.map((f) => ({ f, text: readFileSync(path.join(SRC, f), "utf8") }));
  expect(sources.filter(({ text }) => OPENS.test(text)).length).toBeGreaterThan(5); // the scan sees them
  expect(sources.filter(({ text }) => forgetsToHold(text)).map(({ f }) => f)).toEqual([]);
});

test("the scan catches a panel that does not hold", () => {
  expect(forgetsToHold('<div role="dialog" aria-label="New">')).toBe(true);
  expect(forgetsToHold("return createPortal(<p />, document.body);")).toBe(true);
  expect(forgetsToHold('useHoldLayout();\nreturn <div role="dialog">')).toBe(false);
  expect(forgetsToHold('<Sheet title="New" onClose={close}>')).toBe(false);
});
