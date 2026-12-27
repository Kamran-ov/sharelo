// Ticket 073: a new GET address needs a decision whether its answer may stay on the device, and there is one way out of
// a session, which empties the device.
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";

import schema from "../src/api/schema.json";
import { DECISIONS } from "../src/lib/savedReads";

const SRC = path.resolve(__dirname, "..", "src");

export function undecided(paths: Record<string, object>, decided: Record<string, unknown>): string[] {
  return Object.entries(paths)
    .filter(([, operations]) => "get" in operations)
    .map(([p]) => p.replace(/^\/api/, ""))
    .filter((p) => !(p in decided));
}

test("every GET address of the API is listed as kept or not kept", () => {
  expect(undecided(schema.paths, DECISIONS)).toEqual([]);
  const all = Object.keys(schema.paths).map((p) => p.replace(/^\/api/, ""));
  expect(Object.keys(DECISIONS).filter((p) => !all.includes(p))).toEqual([]);
});

test("the check fails for an address without a decision", () => {
  expect(undecided({ "/api/new/": { get: {} }, "/api/me": { get: {} }, "/api/only-post/": { post: {} } }, { "/me": true })).toEqual(["/new/"]);
});

const walk = (dir: string): string[] =>
  readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    return statSync(full).isDirectory() ? walk(full) : [full];
  });

test("signing out and deleting the account go through the clean-up", () => {
  const files = walk(SRC).filter((f) => /\.tsx?$/.test(f) && !/\.test\.tsx?$|\/api\//.test(f));
  const callers = (re: RegExp) => files.filter((f) => re.test(readFileSync(f, "utf8"))).map((f) => path.relative(SRC, f));
  expect(callers(/"\/auth\/logout"/)).toEqual(["lib/push.ts"]);
  const deleting = callers(/"POST", "\/account\/delete"/);
  expect(deleting).toEqual(["pages/Account.tsx"]);
  for (const f of ["lib/push.ts", ...deleting]) expect(readFileSync(path.join(SRC, f), "utf8")).toContain("forgetThisPerson()");
  // One module writes to the browser's database.
  expect(callers(/\bindexedDB\b/)).toEqual(["lib/deviceStore.ts"]);
});
