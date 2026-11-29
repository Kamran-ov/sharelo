// Ticket 044 class 17: `toISOString()` is a UTC instant, so `.slice(0, 10)` of it is yesterday
// between 00:00 and 01:00/02:00 in Rome. Dates come from lib/dates.ts (localToday, dateInZone).
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";

const SRC = path.resolve(__dirname, "..", "src");

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    return statSync(full).isDirectory() ? walk(full) : [full];
  });
}

/** `line: text` for every toISOString( call; comments mentioning it are allowed. */
export function isoStringUses(text: string): string[] {
  return text.split("\n").flatMap((line, i) => {
    const code = line.replace(/\/\/.*$/, "").replace(/\/\*.*?\*\//g, "").trim();
    if (code.startsWith("*")) return [];
    return /\btoISOString\s*\(/.test(code) ? [`${i + 1}: ${line.trim()}`] : [];
  });
}

test("no source file builds a date from toISOString", () => {
  const offenders = walk(SRC)
    .filter((f) => /\.tsx?$/.test(f) && !/\.test\.tsx?$/.test(f))
    .flatMap((f) => isoStringUses(readFileSync(f, "utf8")).map((l) => `${path.relative(SRC, f)}:${l}`));
  expect(offenders).toEqual([]);
});

test("the scan catches a toISOString date", () => {
  expect(isoStringUses("const today = new Date().toISOString().slice(0, 10);")).toHaveLength(1);
  expect(isoStringUses("const t = d.toISOString ();")).toHaveLength(1);
  expect(isoStringUses("// never toISOString().slice: that is UTC")).toEqual([]);
  expect(isoStringUses(" * toISOString() would be UTC")).toEqual([]);
});
