import { clean, readAmount, type TypedUnit } from "./shopping";

// Ticket 093 §6: "milk 2 l" → name and amount. Pure. An amount stands at the beginning or at the end; the person sees
// how it was read and can change it, so nothing here has to guess.

export interface ShoppingLine {
  name: string;
  /** As typed, for the field; "" = none. */
  amount: string;
  unit: TypedUnit;
}

const WORDS: Record<TypedUnit, string[]> = {
  piece: ["pc", "pcs", "piece", "pieces", "pz", "pezzi", "pezzo", "x"],
  g: ["g", "gr", "gram", "grams", "grammi"],
  kg: ["kg", "kilo", "kilos", "kilogram", "kilograms", "chilo", "chili"],
  ml: ["ml"],
  cl: ["cl"],
  dl: ["dl"],
  l: ["l", "lt", "liter", "liters", "litre", "litres", "litro", "litri"],
};
const UNIT_OF = new Map(Object.entries(WORDS).flatMap(([unit, words]) => words.map((w) => [w, unit as TypedUnit])));
const NUMBER = /^\d+(?:[.,]\d+)?$/;
const GLUED = /^(\d+(?:[.,]\d+)?)(\p{L}+)$/u;

interface Found {
  amount: string;
  unit: TypedUnit;
  /** How many words it takes. */
  words: number;
  named: boolean;
}

/** The amount that these words begin with (`fromEnd`: end with). */
function amountAt(words: string[], fromEnd: boolean): Found | null {
  const [a, b] = fromEnd ? [words[words.length - 2], words[words.length - 1]] : [words[0], words[1]];
  const one = (fromEnd ? b : a)?.toLowerCase();
  if (one === undefined) return null;
  const glued = GLUED.exec(one);
  const unit = glued && UNIT_OF.get(glued[2]);
  if (glued && unit) return { amount: glued[1], unit, words: 1, named: true };
  const times = /^x(\d+)$/.exec(one);
  if (times) return { amount: times[1], unit: "piece", words: 1, named: true };
  const two = a !== undefined && b !== undefined ? [a.toLowerCase(), b.toLowerCase()] : null;
  if (two && NUMBER.test(two[0]) && UNIT_OF.has(two[1])) return { amount: two[0], unit: UNIT_OF.get(two[1])!, words: 2, named: true };
  if (two && fromEnd && two[0] === "x" && NUMBER.test(two[1])) return { amount: two[1], unit: "piece", words: 2, named: true };
  return NUMBER.test(one) ? { amount: one, unit: "piece", words: 1, named: false } : null;
}

export function parseShoppingLine(text: string): ShoppingLine {
  const words = clean(text).split(" ").filter(Boolean);
  const nothing: ShoppingLine = { name: words.join(" "), amount: "", unit: "piece" };
  const found = [
    { ...amountAt(words, true), fromEnd: true },
    { ...amountAt(words, false), fromEnd: false },
  ].filter((f): f is Found & { fromEnd: boolean } => f.words !== undefined && f.words < words.length && readAmount(f.amount!, f.unit!) !== null);
  // "2 apples 1 kg": the one with a unit says more.
  const best = found.find((f) => f.named) ?? found[0];
  if (!best) return nothing;
  const rest = best.fromEnd ? words.slice(0, -best.words) : words.slice(best.words);
  // "2 kg of apples", "1 kg di patate"
  if (!best.fromEnd && rest.length > 1 && ["of", "di"].includes(rest[0].toLowerCase())) rest.shift();
  return { name: rest.join(" "), amount: best.amount, unit: best.unit };
}
