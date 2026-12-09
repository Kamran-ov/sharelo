// Ticket 046 (ADR 013): the Splitwise API key lives in the page's component state only. It never
// goes to browser storage, a TanStack Query key (the cache), or a URL.
import { readFileSync } from "node:fs";
import path from "node:path";

const SRC = path.resolve(__dirname, "..", "src");
const FILES = ["pages/SplitwiseApiImport.tsx", "pages/useSplitwiseApiImport.ts", "desktop/screens/DesktopSplitwiseApiImport.tsx", "lib/splitwiseApi.ts"];

export function keyLeaks(text: string): string[] {
  const out: string[] = [];
  if (/\b(localStorage|sessionStorage|indexedDB)\b/.test(text)) out.push("browser storage");
  if (/queryKey:[^\n]*\bapiKey\b/.test(text)) out.push("query key");
  if (/`[^`]*\$\{\s*apiKey[^`]*`/.test(text)) out.push("template string (URL)");
  if (/console\.\w+\([^)]*apiKey/.test(text)) out.push("console");
  return out;
}

test("the Splitwise key is never stored, cached, logged or put in a URL", () => {
  for (const f of FILES) {
    expect([f, keyLeaks(readFileSync(path.join(SRC, f), "utf8"))]).toEqual([f, []]);
  }
});

test("the scan catches each leak", () => {
  expect(keyLeaks('localStorage.setItem("k", apiKey)')).toEqual(["browser storage"]);
  expect(keyLeaks('useQuery({ queryKey: ["sw", apiKey] })')).toEqual(["query key"]);
  expect(keyLeaks("api('POST', `/splitwise/?key=${apiKey}`)")).toEqual(["template string (URL)"]);
  expect(keyLeaks("console.log(apiKey)")).toEqual(["console"]);
  expect(keyLeaks("api('POST', '/splitwise/groups/', {}, keyHeaders(apiKey))")).toEqual([]);
});
