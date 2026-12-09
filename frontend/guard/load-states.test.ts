// Ticket 038: "could not load" is never shown as "nothing here". In a file that reads a query, an
// empty check must live in <QueryState empty=…> or test isError/isSuccess on the same expression.
// A deliberate exception carries a trailing `// load-state: <reason>` comment.
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";

const SRC = path.resolve(__dirname, "..", "src");
const DIRS = ["pages", "components", "desktop"];

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    return statSync(full).isDirectory() ? walk(full) : [full];
  });
}

const QUERY_HOOK = /\buse(Query|Queries|InfiniteQuery|Report|BudgetStatus|Budgets|HomeIsSolo|Me)\b|useQuery\(/;
const EMPTY_CHECK = /\.length\s*===\s*0|\?\?\s*0\)\s*===\s*0|\btotal\s*===\s*0|!\s*[\w.?]+\.length\b|\.length\s*<\s*1\b/;
const ALLOWED = /\bempty=|isError|isSuccess|\/\/\s*load-state:/;

/** `line: text` for every empty check that is not guarded. Empty when the file reads no query. */
export function unguardedEmptyChecks(text: string): string[] {
  if (!QUERY_HOOK.test(text)) return [];
  return text.split("\n").flatMap((line, i) => (EMPTY_CHECK.test(line) && !ALLOWED.test(line) ? [`${i + 1}: ${line.trim()}`] : []));
}

test("no query page renders an empty state without an error check", () => {
  const offenders = DIRS.flatMap((d) => walk(path.join(SRC, d)))
    .filter((f) => /\.tsx?$/.test(f) && !/\.test\.tsx?$/.test(f))
    .flatMap((f) => unguardedEmptyChecks(readFileSync(f, "utf8")).map((l) => `${path.relative(SRC, f)}:${l}`));
  expect(offenders).toEqual([]);
});

test("the scan catches an empty check without an error check", () => {
  const page = (line: string) => `const q = useQuery({ queryKey: ["x"] });\n${line}\n`;
  expect(unguardedEmptyChecks(page('{(q.data?.rows.length ?? 0) === 0 && <p>No trips.</p>}'))).toHaveLength(1);
  expect(unguardedEmptyChecks(page("{q.data && q.data.total === 0 && <p>Nothing spent.</p>}"))).toHaveLength(1);
  expect(unguardedEmptyChecks(page("{!rows.length && <p>None.</p>}"))).toHaveLength(1);
  expect(unguardedEmptyChecks(page("{rows.length < 1 && <p>None.</p>}"))).toHaveLength(1);
  expect(unguardedEmptyChecks(page("<QueryState query={q} empty={(d) => d.rows.length === 0}>"))).toEqual([]);
  expect(unguardedEmptyChecks(page("{q.isSuccess && rows.length === 0 && <p>None.</p>}"))).toEqual([]);
  expect(unguardedEmptyChecks(page("{rows.length === 0 && null} // load-state: hidden badge"))).toEqual([]);
  expect(unguardedEmptyChecks("{rows.length === 0 && <p>None.</p>}")).toEqual([]); // no query in the file
});
