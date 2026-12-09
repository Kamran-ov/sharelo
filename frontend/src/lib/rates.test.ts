import { manualRatesFor, missingLabel, parseRateInput } from "./rates";

test("parseRateInput accepts a point or a comma and returns the exact decimal string", () => {
  expect(parseRateInput("30788.57")).toBe("30788.57");
  expect(parseRateInput(" 30788,57 ")).toBe("30788.57");
  expect(parseRateInput("1.95583")).toBe("1.95583");
  expect(parseRateInput("0.10000001")).toBe("0.10000001");
  expect(parseRateInput("31000")).toBe("31000");
});

test("parseRateInput refuses what the server would refuse", () => {
  for (const bad of ["", "0", "0.000", "-1", "+1", "abc", "1.123456789", "1e3", "1.000,5", "12345678901"]) {
    expect(parseRateInput(bad)).toBeNull();
  }
});

test("missingLabel names the currency, the day count and the span", () => {
  expect(missingLabel({ currency: "VND", from: "2026-04-03", to: "2026-05-12", days: 12 })).toBe("VND · 12 days, 3 Apr 2026 – 12 May 2026");
  expect(missingLabel({ currency: "THB", from: "2026-04-03", to: "2026-04-03", days: 1 })).toBe("THB · 1 day, 3 Apr 2026");
});

test("manualRatesFor keeps earlier entries, replaces a currency, and waits for every rate", () => {
  const vnd = { currency: "VND", from: "2026-04-03", to: "2026-04-12", days: 2 };
  const php = { currency: "PHP", from: "2026-05-01", to: "2026-05-01", days: 1 };
  const earlier = [{ currency: "THB", from: "2026-01-01", to: "2026-01-02", rate: "38" }];
  expect(manualRatesFor([vnd, php], { VND: "30000" }, earlier)).toBeNull();
  expect(manualRatesFor([vnd], { VND: "30000,5" }, earlier)).toEqual([
    { currency: "THB", from: "2026-01-01", to: "2026-01-02", rate: "38" },
    { currency: "VND", from: "2026-04-03", to: "2026-04-12", rate: "30000.5" },
  ]);
});
