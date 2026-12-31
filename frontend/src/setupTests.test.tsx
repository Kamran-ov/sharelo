// 077: how long every frontend test waits (setupTests.ts). `make test` runs lint, pytest and vitest at once, and one
// second for an element was sometimes too short there.
import { act, getConfig, render, screen } from "@testing-library/react";
import { useEffect, useState } from "react";

function Late({ ms }: { ms: number }) {
  const [here, setHere] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setHere(true), ms);
    return () => clearTimeout(timer);
  }, [ms]);
  return here ? <p>Here at last</p> : null;
}

afterEach(() => void vi.useRealTimers());

test("test_an_element_that_takes_longer_than_a_second_is_found", async () => {
  render(<Late ms={1500} />);
  expect(await screen.findByText("Here at last")).toBeInTheDocument();
});

test("test_an_element_that_never_appears_still_fails_and_is_named", async () => {
  // Testing Library does not know vitest's fake timers, so its wait runs on the faked setTimeout and moves only here.
  vi.useFakeTimers();
  const pass = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
  render(<p>Something else</p>);
  let failure: Error | undefined;
  screen.findByRole("button", { name: "Never here" }).catch((e: Error) => (failure = e));
  await pass(4900);
  expect(failure).toBeUndefined();
  await pass(200);
  expect(failure?.message).toContain('Unable to find role="button" and name "Never here"');
});

test("test_the_limit_of_a_test_is_above_the_wait_for_an_element", () => {
  // Vitest 5 has no public way to read its limit. If the limit came first, a failure would say "Test timed out" and not
  // which element is missing.
  const { testTimeout } = (globalThis as unknown as { __vitest_worker__: { config: { testTimeout: number } } }).__vitest_worker__.config;
  expect(testTimeout).toBeGreaterThanOrEqual(2 * getConfig().asyncUtilTimeout);
});
