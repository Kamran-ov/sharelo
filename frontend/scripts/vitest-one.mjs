// Ticket 037: run one vitest file (optionally `-t <title grep>`) and fail when 0 tests ran.
// `vitest run <file> -t "<no match>"` exits 0, so a typo in a filter looks like a green run.
//   node scripts/vitest-one.mjs src/lib/money.test.ts [-t "formats"]
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const args = process.argv.slice(2);
if (args.length === 0 || args[0].startsWith("-")) {
  console.error('usage: node scripts/vitest-one.mjs <file> [-t "<title grep>"]');
  process.exit(2);
}

const dir = mkdtempSync(join(tmpdir(), "vitest-one-"));
const report = join(dir, "report.json");
let code;
try {
  const run = spawnSync(
    "npx",
    ["vitest", "run", ...args, "--reporter=default", "--reporter=json", `--outputFile.json=${report}`],
    { stdio: "inherit", env: { ...process.env, TZ: "Europe/Rome" } },
  );
  code = run.status ?? 1;
  // Tests filtered out by -t are reported as skipped inside numTotalTests: count only
  // tests that actually ran.
  let ran = 0;
  try {
    const summary = JSON.parse(readFileSync(report, "utf8"));
    ran = (summary.numPassedTests ?? 0) + (summary.numFailedTests ?? 0);
  } catch {
    ran = 0; // no report = vitest found nothing to run (or crashed): never a pass
  }
  if (ran === 0) {
    console.error(`vitest ran 0 tests (filter matched nothing): ${args.join(" ")}`);
    code = 1;
  }
} finally {
  rmSync(dir, { recursive: true, force: true });
}
process.exit(code);
