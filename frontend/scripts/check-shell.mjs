// Ticket 073 (ADR 030): offline the app starts from the service worker's precached index.html. It must be in the
// precache with a revision, together with every script and style it loads, or an offline start is a blank page and the
// waiting expenses cannot be reached.
//   node scripts/check-shell.mjs [dist]
import { readFileSync } from "node:fs";
import path from "node:path";

const dist = path.resolve(process.argv[2] ?? "dist");
const worker = readFileSync(path.join(dist, "sw.js"), "utf8");
const html = readFileSync(path.join(dist, "index.html"), "utf8");

const kept = new Map([...worker.matchAll(/\{\s*"?url"?:\s*"([^"]+)",\s*"?revision"?:\s*(null|"[^"]*")\s*\}/g)].map((m) => [m[1].replace(/^\//, ""), m[2]]));
const problems = [];
if (!kept.has("index.html")) problems.push("index.html is not in the precache manifest");
else if (!/^".+"$/.test(kept.get("index.html"))) problems.push("index.html has no revision in the precache manifest");

const loads = [...html.matchAll(/<(?:script|link)\b[^>]*>/g)].flatMap(([tag]) => {
  const url = /\b(?:src|href)="(\/[^"]+)"/.exec(tag)?.[1];
  const needed = tag.startsWith("<script") || /\brel="(?:stylesheet|modulepreload|preload)"/.test(tag);
  return url && needed ? [url.slice(1)] : [];
});
if (loads.length === 0) problems.push("index.html loads no script: is this a build?");
for (const url of loads) if (!kept.has(url)) problems.push(`${url} is loaded by index.html but not in the precache manifest`);

if (problems.length > 0) {
  console.error(`check-shell: ${dist}\n  ${problems.join("\n  ")}`);
  process.exit(1);
}
console.log(`check-shell: index.html and its ${loads.length} files are precached together`);
