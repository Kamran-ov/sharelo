import { spawnSync } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

const HTML = '<head><script type="module" crossorigin src="/assets/a.js"></script><link rel="stylesheet" href="/assets/a.css"><link rel="icon" href="/favicon.svg"></head>';
const entry = (url: string, revision: string | null) => `{url:"${url}",revision:${revision === null ? "null" : `"${revision}"`}}`;
const FULL = [entry("index.html", "abc"), entry("assets/a.js", null), entry("assets/a.css", null)];

function check(entries: string[], html = HTML) {
  const dir = mkdtempSync(path.join(tmpdir(), "check-shell-"));
  try {
    writeFileSync(path.join(dir, "sw.js"), `e.precacheAndRoute([${entries.join(",")}],{})`);
    writeFileSync(path.join(dir, "index.html"), html);
    const run = spawnSync("node", [path.resolve(__dirname, "../scripts/check-shell.mjs"), dir], { encoding: "utf8" });
    return { code: run.status, said: run.stdout + run.stderr };
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

test("a complete precache passes", () => expect(check(FULL)).toMatchObject({ code: 0 }));

test.each([
  ["without index.html", FULL.slice(1), HTML, "index.html is not in the precache"],
  ["without a revision", [entry("index.html", null), ...FULL.slice(1)], HTML, "no revision"],
  ["with one script missing", [FULL[0], FULL[2]], HTML, "assets/a.js is loaded by index.html but not"],
  ["with one style missing", FULL.slice(0, 2), HTML, "assets/a.css is loaded by index.html but not"],
  ["with an index.html that loads nothing", FULL, "<p>down</p>", "loads no script"],
])("fails %s", (_name, entries, html, reason) => {
  const r = check(entries, html);
  expect(r.code).toBe(1);
  expect(r.said).toContain(reason);
});
