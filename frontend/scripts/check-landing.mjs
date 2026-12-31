// Ticket 085: what a phone downloads for the landing page before its pictures: the page itself, its styles, scripts and
// every font its styles name (a browser may take fewer). Uncompressed, so the real transfer is smaller. It also must not
// start the service worker, which would download the whole app.
//   node scripts/check-landing.mjs [dist]
import { existsSync, readFileSync, statSync } from "node:fs";
import path from "node:path";

const LIMIT = 200_000;
const dist = path.resolve(process.argv[2] ?? "dist");
const html = readFileSync(path.join(dist, "landing.html"), "utf8");
const problems = [];
const files = new Set(["landing.html"]);

const local = (url) => url.replace(/^\//, "").replace(/[?#].*$/, "");
for (const [tag] of html.matchAll(/<(?:script|link)\b[^>]*>/g)) {
  const url = /\b(?:src|href)="(\/[^"]+)"/.exec(tag)?.[1];
  if (url && (tag.startsWith("<script") || /\brel="(?:stylesheet|modulepreload|preload)"/.test(tag))) files.add(local(url));
}
for (const file of files) {
  if (!existsSync(path.join(dist, file))) problems.push(`${file} does not exist`);
  else if (file.endsWith(".css")) for (const [, url] of readFileSync(path.join(dist, file), "utf8").matchAll(/url\(["']?(\/[^"')]+)/g)) files.add(local(url));
  else if (file.endsWith(".js")) for (const [, name] of readFileSync(path.join(dist, file), "utf8").matchAll(/(?:from|import)\s*["']\.\/([^"']+)["']/g)) files.add(path.posix.join(path.posix.dirname(file), name));
}
if (/registerSW|serviceWorker/.test(html)) problems.push("landing.html starts the service worker");
for (const part of ["demo", "sign-up"]) if (!html.includes(`<!--${part}-->`) || !html.includes(`<!--/${part}-->`)) problems.push(`the server cannot find the part "${part}"`);
for (const [, url] of html.matchAll(/\b(?:src|srcset)="(\/landing\/[^"]+)"/g)) if (!existsSync(path.join(dist, local(url)))) problems.push(`${url} does not exist`);
if (!existsSync(path.join(dist, "landing/preview.png"))) problems.push("landing/preview.png does not exist");

const sizes = [...files].filter((f) => existsSync(path.join(dist, f))).map((f) => [f, statSync(path.join(dist, f)).size]);
const total = sizes.reduce((sum, [, size]) => sum + size, 0);
if (total > LIMIT) problems.push(`${total} bytes before the pictures, ${LIMIT} allowed:\n    ${sizes.map(([f, s]) => `${s} ${f}`).join("\n    ")}`);

if (problems.length > 0) {
  console.error(`check-landing: ${dist}\n  ${problems.join("\n  ")}`);
  process.exit(1);
}
console.log(`check-landing: ${total} bytes in ${sizes.length} files before the pictures (${LIMIT} allowed)`);
