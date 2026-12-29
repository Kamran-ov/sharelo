import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

const PARTS = "<!--demo-->a<!--/demo--><!--sign-up-->b<!--/sign-up-->";
const HTML = `<head><script src="/landing/installed.js"></script><link rel="stylesheet" href="/assets/landing-a.css"></head>${PARTS}<img src="/landing/x.webp"><script type="module" src="/assets/landing-a.js"></script>`;
const FILES: Record<string, string | number> = {
  "landing/installed.js": "1",
  "landing/x.webp": 900_000, // pictures do not count
  "landing/preview.png": 900_000,
  "assets/landing-a.css": '@font-face{src:url("/fonts/a.woff2")}',
  "assets/landing-a.js": 'import"./shared.js";1',
  "assets/shared.js": 1_000,
  "fonts/a.woff2": 60_000,
};

function check(html = HTML, files: Record<string, string | number | null> = {}) {
  const dir = mkdtempSync(path.join(tmpdir(), "check-landing-"));
  try {
    writeFileSync(path.join(dir, "landing.html"), html);
    for (const [name, what] of Object.entries({ ...FILES, ...files })) {
      if (what === null) continue;
      mkdirSync(path.dirname(path.join(dir, name)), { recursive: true });
      writeFileSync(path.join(dir, name), typeof what === "number" ? "x".repeat(what) : what);
    }
    const run = spawnSync("node", [path.resolve(__dirname, "../scripts/check-landing.mjs"), dir], { encoding: "utf8" });
    return { code: run.status, said: run.stdout + run.stderr };
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

test("a small page passes, and counts fonts and shared scripts", () => {
  const r = check();
  expect(r.code).toBe(0);
  const total = Number(/(\d+) bytes in 6 files/.exec(r.said)?.[1]);
  expect(total).toBeGreaterThan(61_000);
  expect(total).toBeLessThan(63_000);
});

test.each<[string, string | undefined, Record<string, string | number | null>, string]>([
  ["a font that is too big", undefined, { "fonts/a.woff2": 199_900 }, "200000 allowed"],
  ["a shared script that is too big", undefined, { "assets/shared.js": 150_000 }, "150000 assets/shared.js"],
  ["the service worker", HTML.replace("</head>", '<script src="/registerSW.js"></script></head>'), { "registerSW.js": "1" }, "starts the service worker"],
  ["a missing picture", undefined, { "landing/x.webp": null }, "/landing/x.webp does not exist"],
  ["a missing preview", undefined, { "landing/preview.png": null }, "preview.png does not exist"],
  ["a missing part", HTML.replace("<!--sign-up-->", ""), {}, 'cannot find the part "sign-up"'],
])("fails on %s", (_name, html, files, reason) => {
  const r = check(html, files);
  expect(r.code).toBe(1);
  expect(r.said).toContain(reason);
});

test("the page says what the ticket allows and nothing invented about others", () => {
  const html = readFileSync(path.resolve(__dirname, "../landing.html"), "utf8");
  const text = html.replace(/<!--[\s\S]*?-->|<[^>]+>/g, " ").replace(/\s+/g, " ");
  expect(text).toContain("Sharelo is not connected to Splitwise.");
  expect(text).toContain("The names and amounts in the pictures are invented.");
  expect(text).not.toMatch(/\d[\d,.]* ?(users|people|households|stars|reviews)|trusted by|rated/i);
  // Brand values come from the tokens here too.
  const css = readFileSync(path.resolve(__dirname, "../src/landing/landing.css"), "utf8");
  expect(css).not.toMatch(/#[0-9a-f]{3,8}\b|rgba?\(/i);
});
