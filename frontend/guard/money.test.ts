// Ticket 044 class 13: every shown amount is grouped ("12,345.67", lib/money.ts formatMoney).
// `centsToInput` is ungrouped on purpose (parseAmount reads it back), so it may only fill an
// input: a line with useState( / initial= / value= / amountText:, or a trailing
// `// money-input: <reason>` comment.
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";

const SRC = path.resolve(__dirname, "..", "src");

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    return statSync(full).isDirectory() ? walk(full) : [full];
  });
}

const USE = /\bcentsToInput\(/;
const INPUT_CONTEXT = /useState\(|\binitial=|\bvalue=|\bamountText:|\/\/\s*money-input:/;

/** `line: text` for every centsToInput call outside an input context. */
export function displayedInputText(text: string): string[] {
  return text.split("\n").flatMap((line, i) => (USE.test(line) && !INPUT_CONTEXT.test(line) && !/export function centsToInput/.test(line) ? [`${i + 1}: ${line.trim()}`] : []));
}

test("ungrouped input text is never shown as an amount", () => {
  const offenders = walk(SRC)
    .filter((f) => /\.tsx?$/.test(f) && !/\.test\.tsx?$/.test(f))
    .flatMap((f) => displayedInputText(readFileSync(f, "utf8")).map((l) => `${path.relative(SRC, f)}:${l}`));
  expect(offenders).toEqual([]);
});

test("the scan catches centsToInput used for display", () => {
  expect(displayedInputText("<span>{centsToInput(row.amount_cents)} EUR</span>")).toHaveLength(1);
  expect(displayedInputText("const [amount, setAmount] = useState(centsToInput(t.amount_cents));")).toEqual([]);
  expect(displayedInputText("<AmountInput initial={centsToInput(b.amount_cents)} />")).toEqual([]);
  expect(displayedInputText("[id, centsToInput(c)]), // money-input: split fields")).toEqual([]);
});
