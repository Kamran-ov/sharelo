import "@testing-library/jest-dom/vitest";

// Ticket 026: a React Router future-flag warning fails the test that printed it, so a router
// without ROUTER_FUTURE cannot slip back in. Every other warning passes through unchanged.
const FLAG_WARNING = "React Router Future Flag Warning";
const flagWarnings: string[] = [];
const realWarn = console.warn.bind(console);

console.warn = (...args: unknown[]) => {
  const text = args.map(String).join(" ");
  if (text.includes(FLAG_WARNING)) {
    flagWarnings.push(text);
    return;
  }
  realWarn(...args);
};

/** The flag warnings captured since the last call; clears them. */
export function takeRouterFlagWarnings(): string[] {
  return flagWarnings.splice(0);
}

afterEach(() => {
  const caught = takeRouterFlagWarnings();
  if (caught.length) {
    throw new Error(`React Router future-flag warning(s); pass future={ROUTER_FUTURE}:\n${caught.join("\n")}`);
  }
});
