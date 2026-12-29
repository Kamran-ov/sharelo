// Ticket 085: a demo is the same app under /demo. An address written by hand would leave it and reach the real account of
// the same browser, and a name written by hand would mix what the two keep on the device.
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";

const SRC = path.resolve(__dirname, "..", "src");

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    return statSync(full).isDirectory() ? walk(full) : [full];
  });
}

const RULES: [string, RegExp][] = [
  ["use apiUrl()", /["'`]\/api\b/],
  ["use kept", /\b(?:localStorage|sessionStorage)\b/],
  ["use ownName()", /(?:indexedDB\.open|new BroadcastChannel|locks\.request)\((?!ownName\()/],
];

export function handWritten(text: string): string[] {
  return text.split("\n").flatMap((line, i) => {
    const code = line.replace(/\/\*\*?.*?\*\/|^\s*(?:\/\/|\*|\/\*).*$/g, "");
    return code.includes("// demo-exempt:") ? [] : RULES.filter(([, re]) => re.test(code)).map(([rule]) => `${i + 1}: ${rule}: ${line.trim()}`);
  });
}

// lib/demo.ts is where the names are made; the landing page is not part of the app; types.ts is generated.
const LEFT_OUT = new Set(["lib/demo.ts", "landing/landing.ts", "api/types.ts", "desktop/testkit.tsx"]);

test("every address and every name on the device goes through lib/demo.ts", () => {
  const found = walk(SRC)
    .filter((f) => /\.tsx?$/.test(f) && !/\.test\.tsx?$|setupTests/.test(f) && !LEFT_OUT.has(path.relative(SRC, f)))
    .flatMap((f) => handWritten(readFileSync(f, "utf8")).map((l) => `${path.relative(SRC, f)}:${l}`));
  expect(found).toEqual([]);
});

test("the scan sees what it looks for", () => {
  for (const line of ['fetch("/api/me")', "href={`/api/x/${id}`}", "window.localStorage.getItem(KEY)", 'indexedDB.open("x", 1)', 'navigator.locks.request("x", run)']) expect(handWritten(line)).toHaveLength(1);
  for (const line of ["fetch(apiUrl(path))", "// from /api/me", 'indexedDB.open(ownName("x"), 1)', "import type { X } from \"./api\";"]) expect(handWritten(line)).toEqual([]);
});
