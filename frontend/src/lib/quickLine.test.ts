import { dayBefore } from "./dates";
import { parseQuickLine, readNumber } from "./quickLine";

const CTX = { codes: ["EUR", "USD", "GBP", "TRY", "RON"], today: "2026-12-25" };
const read = (text: string, choice?: number) => parseQuickLine(text, CTX, choice ?? null);
/** [cents, currency, description, date word] */
const short = (text: string) => {
  const r = read(text);
  return [r.cents, r.currency, r.description, r.dateWord];
};

test.each([
  ["12", 1200],
  ["12.5", 1250],
  ["12,50", 1250],
  [".50", 50],
  ["0.50", 50],
  ["1,234.50", 123450],
  ["1.234,50", 123450],
  ["1.234", 123400],
  ["1,234", 123400],
  ["1'234", 123400],
  ["1’234.5", 123450],
  ["1,234,567.00", 123456700],
])("test_number_%s_is_%i_cents", (text, cents) => {
  expect(readNumber(text)?.cents).toBe(cents);
});

test.each(["12,34,567", "1,234,50", "1.234.50", "007", "0.125", "0", "50%", "7up", "24/12", "-5", "12.505.1", "12.", "", ".", "1234567890", "12.5055"])("test_%s_is_not_an_amount", (text) => {
  expect(readNumber(text)).toBeNull();
});

test.each([
  ["12.50 mercato", [1250, null, "mercato", null]],
  ["mercato 12,50", [1250, null, "mercato", null]],
  ["  12.50   big   shop ", [1250, null, "big shop", null]],
  ["12.50", [1250, null, "", null]],
  ["", [null, null, "", null]],
  ["mercato", [null, null, "mercato", null]],
  ["Terminal 3 taxi", [null, null, "Terminal 3 taxi", null]],
  ["2 coffees 3.50", [350, null, "2 coffees", null]],
  ["12.50 shirt 50%", [1250, null, "shirt 50%", null]],
  ["20 gbp taxi", [2000, "GBP", "taxi", null]],
  ["taxi 20 GBP", [2000, "GBP", "taxi", null]],
  ["gbp 20 taxi", [2000, "GBP", "taxi", null]],
  ["€20 taxi", [2000, "EUR", "taxi", null]],
  ["taxi 1.234,50€", [123450, "EUR", "taxi", null]],
  ["20eur taxi", [2000, "EUR", "taxi", null]],
  ["$ 20 taxi", [2000, "USD", "taxi", null]],
  ["20 TRY taxi", [2000, "TRY", "taxi", null]],
  ["20 try taxi", [2000, null, "try taxi", null]],
  ["20 Ron taxi", [2000, null, "Ron taxi", null]],
  ["20 xyz taxi", [2000, null, "xyz taxi", null]],
  ["terminal 3 taxi 20 eur tip", [2000, "EUR", "terminal 3 taxi tip", null]],
  ["yesterday 20 taxi", [2000, null, "taxi", "yesterday"]],
  ["20 taxi Yesterday", [2000, null, "taxi", "yesterday"]],
  ["20 yesterday taxi", [2000, null, "taxi", "yesterday"]],
  ["taxi 20 today", [2000, null, "taxi", "today"]],
  ["20 the yesterday bar", [2000, null, "the yesterday bar", null]],
  ["7 days pass 20.00", [2000, null, "7 days pass", null]],
  ["7 days pass 20 eur", [2000, "EUR", "7 days pass", null]],
])("test_line_%s", (text, expected) => {
  expect(short(text)).toEqual(expected);
  expect(read(text).choices).toEqual([]);
});

test("test_two_possible_amounts_are_asked_never_guessed", () => {
  const asked = read("7 days pass 20 yesterday");
  expect(asked.cents).toBeNull();
  expect(asked.choices).toEqual([
    { cents: 700, currency: null, description: "days pass 20" },
    { cents: 2000, currency: null, description: "7 days pass" },
  ]);
  const answered = read("7 days pass 20 yesterday", 1);
  expect([answered.cents, answered.description, answered.dateWord, answered.choices]).toEqual([2000, "7 days pass", "yesterday", []]);
});

test("test_two_marked_amounts_are_asked", () => {
  expect(read("10 eur taxi 20 usd").choices.map((c) => [c.cents, c.currency])).toEqual([
    [1000, "EUR"],
    [2000, "USD"],
  ]);
});

test.each([
  ["1 234,50 rent", [123450, 23450]],
  ["rent 1 234,50", [123450, 23450]],
  ["rent 1 234,50 eur", [123450, 23450]],
  ["7 200 pass", [720000, 700, 20000]],
])("test_a_space_inside_a_number_is_asked: %s", (text, cents) => {
  const r = read(text);
  expect(r.cents).toBeNull();
  expect(r.choices.map((c) => c.cents)).toEqual(cents);
});

test("test_a_choice_that_is_not_offered_leaves_the_question", () => {
  expect(read("7 days pass 20", 9).choices).toHaveLength(2);
});

test.each([
  ["2027-01-01", "2026-12-31"],
  ["2026-03-01", "2026-02-28"],
  ["2028-03-01", "2028-02-29"],
  ["2026-03-29", "2026-03-28"], // clocks go forward
  ["2026-03-30", "2026-03-29"],
  ["2026-10-25", "2026-10-24"], // clocks go back
  ["2026-10-26", "2026-10-25"],
])("test_yesterday_of_%s_is_%s", (today, yesterday) => {
  expect(dayBefore(today)).toBe(yesterday);
  expect(parseQuickLine("5 tea yesterday", { ...CTX, today }).date).toBe(yesterday);
});
