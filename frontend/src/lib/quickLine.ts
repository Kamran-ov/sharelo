import { dayBefore } from "./dates";
import { parseAmount } from "./money";

// Ticket 069 §1: one typed line → amount, currency, description, date. Pure. When two numbers could
// be the amount it asks (`choices`) instead of picking one: "7 days pass 20" must never save 7.00.

export interface QuickChoice {
  cents: number;
  currency: string | null;
  description: string;
}

export interface QuickLine {
  /** null: no amount in the line, or `choices` has to be answered first. */
  cents: number | null;
  currency: string | null;
  date: string | null;
  dateWord: "today" | "yesterday" | null;
  description: string;
  /** Not empty: the line has more than one possible amount and `choice` names none of them. */
  choices: QuickChoice[];
}

export interface QuickContext {
  /** Currency codes the form offers. */
  codes: string[];
  /** The device's calendar day, YYYY-MM-DD. */
  today: string;
}

interface Num {
  cents: number;
  decimals: boolean;
}

interface Candidate extends Num {
  currency: string | null;
  used: number[];
}

const PLAIN = /^(0|[1-9]\d*)?(?:[.,](\d{1,2}))?$/;
// One separator before exactly three digits is thousands: money has at most two decimals.
const GROUPED = /^([1-9]\d{0,2}(?:([.,'’])\d{3})(?:\2\d{3})*)(?:([.,])(\d{1,2}))?$/;
const LEAD_GROUP = /^[1-9]\d{0,2}$/;
const NEXT_GROUP = /^\d{3}(?:[.,]\d{1,2})?$/;
const SYMBOLS: Record<string, string> = { "€": "EUR", $: "USD", "£": "GBP" };
// "try the new cafe", "Ron": codes that are also words count only in capitals.
const WORDS_TOO = new Set(["TRY", "RON"]);

export function readNumber(token: string): Num | null {
  const grouped = GROUPED.exec(token);
  if (grouped && grouped[3] !== grouped[2]) return toNum(grouped[1].replace(/\D/g, ""), grouped[4]);
  const plain = PLAIN.exec(token);
  return plain && token !== "" ? toNum(plain[1] ?? "", plain[2]) : null;
}

function toNum(whole: string, fraction: string | undefined): Num | null {
  const cents = parseAmount(fraction ? `${whole}.${fraction}` : whole);
  return cents === null ? null : { cents, decimals: fraction !== undefined };
}

function readCurrency(token: string, codes: string[]): string | null {
  const code = SYMBOLS[token] ?? token.toUpperCase();
  if (!codes.includes(code)) return null;
  return WORDS_TOO.has(code) && token !== code ? null : code;
}

/** "€20", "20€", "eur20", "20eur". */
function readGlued(token: string, codes: string[]): (Num & { currency: string }) | null {
  const match = /^([€$£]|[A-Za-z]{3})([\d.,'’]+)$/.exec(token) ?? /^([\d.,'’]+)([€$£]|[A-Za-z]{3})$/.exec(token);
  if (!match) return null;
  const [mark, digits] = /\d/.test(match[1]) ? [match[2], match[1]] : [match[1], match[2]];
  const currency = readCurrency(mark, codes);
  const num = currency && readNumber(digits);
  return num ? { ...num, currency: currency as string } : null;
}

/** Every number that touches or stands next to a currency; each currency word belongs to one number. */
function marked(tokens: string[], codes: string[]): Candidate[] {
  const out: Candidate[] = [];
  const taken = new Set<number>();
  tokens.forEach((token, i) => {
    const glued = readGlued(token, codes);
    if (glued) return void out.push({ ...glued, used: [i] });
    const num = readNumber(token);
    if (!num) return;
    for (const at of [i + 1, i - 1]) {
      const currency = tokens[at] !== undefined && !taken.has(at) ? readCurrency(tokens[at], codes) : null;
      if (currency) {
        taken.add(at);
        return void out.push({ ...num, currency, used: [i, at] });
      }
    }
  });
  return out;
}

/** "1 234,50": one number with a space in it, or two? Every reading, or null when it is not that. */
function spaced(tokens: string[], c: Candidate): Candidate[] | null {
  const i = c.used[0];
  const first = NEXT_GROUP.test(tokens[i]) && LEAD_GROUP.test(tokens[i - 1] ?? "") ? i - 1 : i;
  if (!LEAD_GROUP.test(tokens[first]) || !NEXT_GROUP.test(tokens[first + 1] ?? "")) return null;
  const mark = c.used.slice(1);
  const joined = readNumber(`${tokens[first]}'${tokens[first + 1]}`);
  const second = readNumber(tokens[first + 1]);
  const lead = readNumber(tokens[first]);
  const read = (n: Num | null, used: number[]) => (n ? [{ ...n, currency: c.currency, used: [...used, ...mark] }] : []);
  return [
    ...read(joined, [first, first + 1]),
    ...(second?.decimals ? [] : read(lead, [first])),
    ...read(second, [first + 1]),
  ];
}

const DATE_WORDS = ["today", "yesterday"] as const;
const dateWordOf = (token: string | undefined) => DATE_WORDS.find((w) => w === token?.toLowerCase()) ?? null;

/** The indexes left once a date word at either end is taken off (the last word wins). */
function withoutDate(tokens: string[], left: number[]): { left: number[]; word: QuickLine["dateWord"] } {
  const last = dateWordOf(tokens[left[left.length - 1]]);
  if (last) return { left: left.slice(0, -1), word: last };
  const first = dateWordOf(tokens[left[0]]);
  return first ? { left: left.slice(1), word: first } : { left, word: null };
}

function candidates(tokens: string[], codes: string[]): Candidate[] {
  const named = marked(tokens, codes);
  let found = named;
  if (named.length === 0) {
    const { left } = withoutDate(tokens, tokens.map((_, i) => i));
    const ends = [...new Set([left[0], left[left.length - 1]])].filter((i) => i !== undefined);
    found = ends.flatMap((i) => {
      const num = readNumber(tokens[i]);
      return num ? [{ ...num, currency: null, used: [i] }] : [];
    });
    const exact = found.filter((c) => c.decimals);
    if (exact.length === 1) found = exact;
  }
  return found.length === 1 ? (spaced(tokens, found[0]) ?? found) : found;
}

export function parseQuickLine(text: string, ctx: QuickContext, choice: number | null = null): QuickLine {
  const tokens = text.trim().split(/\s+/).filter(Boolean);
  const found = candidates(tokens, ctx.codes);
  const read = (c: Candidate | null) => {
    const rest = tokens.map((_, i) => i).filter((i) => !c?.used.includes(i));
    const { left, word } = withoutDate(tokens, rest);
    return { description: left.map((i) => tokens[i]).join(" "), word };
  };
  const picked = found.length === 1 ? found[0] : choice !== null ? (found[choice] ?? null) : null;
  const { description, word } = read(picked);
  return {
    cents: picked?.cents ?? null,
    currency: picked?.currency ?? null,
    date: word === "today" ? ctx.today : word === "yesterday" ? dayBefore(ctx.today) : null,
    dateWord: word,
    description,
    choices: picked || found.length < 2 ? [] : found.map((c) => ({ cents: c.cents, currency: c.currency, description: read(c).description })),
  };
}
