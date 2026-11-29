import fs from "node:fs";
import path from "node:path";

import type { Page, TestInfo } from "@playwright/test";

import { expect, test } from "./fixtures";
import { apiCall, HOME, loginAsFixtureUser, resetFixture, seedExpense, worker } from "./helpers";

// KEY (ticket 034): two workers reset and write the SAME fixture at the same time, each on its
// own database (sharelo_w<N>_e2e) behind its own servers, and neither sees the other's row.
// Runs as the `isolation` project before every other project, alone, so both halves start on
// two workers at once; each half also asserts that its partner is on a different worker.
// Three barriers (reset, seeded) make a shared database fail on the row assertions, not on a
// timeout: both resets finish before either writes, both writes finish before either reads.
test.describe.configure({ mode: "parallel" });

const BARRIER_MS = 30_000;

function barrier(info: TestInfo) {
  const dir = path.join(info.project.outputDir, "isolation-barrier");
  fs.mkdirSync(dir, { recursive: true });
  return {
    arrive: (step: string, side: string) => fs.writeFileSync(path.join(dir, `${step}-${side}`), String(worker())),
    waitFor: async (step: string, side: string) => {
      const file = path.join(dir, `${step}-${side}`);
      await expect
        .poll(() => fs.existsSync(file), { timeout: BARRIER_MS, message: `partner ${side} reached "${step}"` })
        .toBe(true);
      return Number(fs.readFileSync(file, "utf8"));
    },
  };
}

async function rows(page: Page) {
  const body = (await apiCall(page, "GET", `/groups/${HOME}/expenses/`)) as {
    count: number;
    results: { description: string }[];
  };
  return { count: body.count, descriptions: body.results.map((r) => r.description) };
}

for (const [side, other] of [
  ["A", "B"],
  ["B", "A"],
] as const) {
  test(`test_two_workers_writing_the_same_fixture_do_not_see_each_other_${side}`, async ({ page }, testInfo) => {
    test.skip(testInfo.config.workers < 2, "needs two workers: E2E_WORKERS >= 2");
    const sync = barrier(testInfo);

    resetFixture();
    sync.arrive("reset", side);
    const partnerWorker = await sync.waitFor("reset", other);
    console.log(`isolation ${side}: worker ${worker()}, partner ${other} on worker ${partnerWorker}`);
    expect(partnerWorker, "the two halves must run on different workers").not.toBe(worker());

    await loginAsFixtureUser(page);
    const fixture = await rows(page);
    await seedExpense(page, { description: `isolation-${side}` });
    sync.arrive("seeded", side);
    await sync.waitFor("seeded", other);

    // A fresh session reads whatever this worker's database now holds.
    await page.context().clearCookies();
    await loginAsFixtureUser(page);
    const seen = await rows(page);
    expect(seen.descriptions, "partner row present").not.toContain(`isolation-${other}`);
    expect(seen.descriptions, "own row missing").toContain(`isolation-${side}`);
    expect(seen.count, "count = fixture + 1").toBe(fixture.count + 1);
  });
}
