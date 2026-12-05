// Ticket 026: every router opts in to the React Router v7 future flags.
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";

const SRC = path.resolve(__dirname, "..", "src");

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    return statSync(full).isDirectory() ? walk(full) : [full];
  });
}

/** `<BrowserRouter …>` / `<MemoryRouter …>` opening tags without future={ROUTER_FUTURE}. */
export function routersWithoutFlags(text: string): string[] {
  const tags = text.match(/<(BrowserRouter|MemoryRouter)\b[^>]*>/g) ?? [];
  return tags.filter((tag) => !tag.includes("future={ROUTER_FUTURE}"));
}

test("every router in src passes future={ROUTER_FUTURE}", () => {
  const offenders = walk(SRC)
    .filter((f) => f.endsWith(".tsx") && path.basename(f) !== "routerFlags.test.tsx")
    .flatMap((f) => routersWithoutFlags(readFileSync(f, "utf8")).map((tag) => `${path.relative(SRC, f)}: ${tag}`));
  expect(offenders).toEqual([]);
  // The app's own router, not only the tests' ones.
  expect(readFileSync(path.join(SRC, "main.tsx"), "utf8")).toContain("<BrowserRouter future={ROUTER_FUTURE}>");
});

test("the scan catches a router without the flags", () => {
  expect(routersWithoutFlags('<MemoryRouter initialEntries={["/"]}>')).toHaveLength(1);
  expect(routersWithoutFlags("<BrowserRouter>")).toHaveLength(1);
  expect(routersWithoutFlags('<MemoryRouter future={ROUTER_FUTURE} initialEntries={["/"]}>')).toEqual([]);
});
