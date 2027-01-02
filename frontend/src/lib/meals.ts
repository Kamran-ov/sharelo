/**
 * Meals from what is at home (096, ADR 044), pure. The server says what is at home and what is missing; this turns it into
 * words, into lines for the shopping list, and into what "We cooked this" sends.
 */
import type { components } from "../api/types";
import { shortDay } from "./dates";
import { kept } from "./demo";
import { addDays, useByText } from "./pantry";
import { amountText, nameKey, readAmount, showAmount, type Amount, type TypedUnit } from "./shopping";

export type MealsData = components["schemas"]["Meals"];
export type Meal = components["schemas"]["Meal"];
export type Round = NonNullable<MealsData["round"]>;
export type Ingredient = Meal["ingredients"][number];
export type Use = Meal["uses"][number];
export type RuleKind = components["schemas"]["FoodRule"]["kind"];
export type CookedBody = components["schemas"]["Cooked"];

// ---- choices, remembered on this device ----

export interface Choices {
  people: number;
  meal: Round["meal"];
  minutes: number | null;
  buy: number;
}
export const MEALS: { value: Choices["meal"]; label: string }[] = [
  { value: "breakfast", label: "Breakfast" },
  { value: "lunch", label: "Lunch" },
  { value: "dinner", label: "Dinner" },
  { value: "snack", label: "Snack" },
];
/** 0 = any: a number, because the switch needs one. */
export const MINUTES: { value: number; label: string }[] = [
  { value: 15, label: "15 min" },
  { value: 30, label: "30 min" },
  { value: 60, label: "1 hour" },
  { value: 0, label: "Any" },
];
export const BUY: { value: number; label: string }[] = [
  { value: 0, label: "Only what we have" },
  { value: 3, label: "Up to 3 to buy" },
];
export const PEOPLE_MAX = 12;
const START: Choices = { people: 2, meal: "dinner", minutes: 30, buy: 0 };
const key = (groupId: number) => `sharelo.meals.${groupId}`;

export function storedChoices(groupId: number): Choices {
  try {
    const was = JSON.parse(kept.getItem(key(groupId)) ?? "{}") as Partial<Choices>;
    return {
      people: Number.isInteger(was.people) && was.people! >= 1 && was.people! <= PEOPLE_MAX ? was.people! : START.people,
      meal: MEALS.find((m) => m.value === was.meal)?.value ?? START.meal,
      minutes: was.minutes === null ? null : (MINUTES.find((m) => m.value !== 0 && m.value === was.minutes)?.value ?? START.minutes),
      buy: BUY.find((b) => b.value === was.buy)?.value ?? START.buy,
    };
  } catch {
    return START;
  }
}
export function storeChoices(groupId: number, choices: Choices): void {
  try {
    kept.setItem(key(groupId), JSON.stringify(choices));
  } catch {
    // not remembered on this device
  }
}

/** The language of the browser, without the country: "it-IT" → "it". */
export function language(of: string = navigator.language): string {
  const found = /^[a-z]{2,3}(?=-|$)/.exec((of ?? "").toLowerCase());
  return found ? found[0] : "en";
}

// ---- words ----

const and = (parts: string[]): string => (parts.length < 2 ? parts.join("") : `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`);
const lower = (text: string) => text.charAt(0).toLowerCase() + text.slice(1);

/** Made from our own dates and never by Claude, so it cannot be wrong, nor say that something can be eaten. */
function soonText(s: Meal["soon"][number], today: string): string {
  const near = s.date === today ? "today" : s.date === addDays(today, 1) ? "tomorrow" : null;
  const when = near && !s.estimate ? `best before ${near}` : lower(useByText(s, today));
  return `${s.name} (${when})`;
}
export function reason(m: Meal, today: string): string {
  if (m.soon.length > 0) return `Uses ${and(m.soon.map((s) => soonText(s, today)))}`;
  if (m.missing === 0) return "Everything is at home";
  return m.missing === 1 ? "1 thing to buy" : `${m.missing} things to buy`;
}

export const minutesText = (n: number): string => (n < 60 ? `${n} min` : n % 60 === 0 ? `${n / 60} h` : `${Math.floor(n / 60)} h ${n % 60} min`);

/** What is wrong with an ingredient that is not at home; "" when nothing is. */
export function lackText(i: Ingredient): string {
  const lacks = amountText({ amount_milli: i.lacks_milli, unit: i.lacks_unit });
  if (i.result === "short") return lacks ? `not enough, ${lacks} more` : "not enough";
  if (i.result === "kept") return `kept for ${i.kept_for}`;
  return i.result === "missing" ? "not at home" : "";
}
export const isMissing = (i: Ingredient): boolean => i.result === "short" || i.result === "kept" || i.result === "missing";

const meals = (n: number) => (n === 1 ? "1 meal" : `${n} meals`);
/** Why ideas were dropped, or "". */
export function leftOutText(out: Round["left_out"]): string {
  const parts = [
    ...out.never.map((r) => `${meals(r.meals)} with ${r.name}`),
    ...(out.missing > 0 ? [`${meals(out.missing)} that ${out.missing === 1 ? "needs" : "need"} more than that`] : []),
    ...(out.time > 0 ? [`${meals(out.time)} that ${out.time === 1 ? "takes" : "take"} longer`] : []),
    ...(out.not_this > 0 ? [`${meals(out.not_this)} you did not want`] : []),
  ];
  return parts.length > 0 ? `Left out: ${and(parts)}.` : "";
}
export function choicesText(r: Pick<Round, "people" | "meal" | "minutes" | "buy">): string {
  const meal = MEALS.find((m) => m.value === r.meal)!.label;
  const time = r.minutes === null ? "any time" : `at most ${minutesText(r.minutes)}`;
  return `${meal} for ${r.people}, ${time}, ${lower(BUY.find((b) => b.value === r.buy)?.label ?? "")}`;
}

// ---- days ----

const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
export function dayText(day: string, today: string): string {
  if (day === today) return "Today";
  if (day === addDays(today, 1)) return "Tomorrow";
  const [y, m, d] = day.split("-").map(Number);
  return `${WEEKDAYS[new Date(y, m - 1, d).getDay()]}, ${shortDay(day)}`;
}
export const planDays = (today: string): string[] => [0, 1, 2, 3, 4, 5, 6].map((n) => addDays(today, n));

// ---- to the shopping list ----

export interface ToBuy extends Amount {
  name: string;
}
/** The missing products, each once, without those that are on the list. Only the amount that is lacking. */
export function toBuy(m: Meal, onList: readonly string[]): ToBuy[] {
  const taken = new Set(onList.map(nameKey));
  const found: ToBuy[] = [];
  for (const i of m.ingredients.filter(isMissing)) {
    const id = nameKey(i.name);
    if (taken.has(id)) continue;
    taken.add(id);
    found.push({ name: i.name, amount_milli: i.lacks_milli, unit: i.lacks_milli === null ? "" : i.lacks_unit });
  }
  return found;
}

// ---- "We cooked this" ----

/** One product on the screen. With an amount the person corrects a number; without, they say what is left. */
export interface UsedLine {
  use: Use;
  /** As it is typed; undefined when nobody knows an amount. */
  amount?: string;
  typed: TypedUnit;
  left: "still" | "little" | "none";
}
export function usedLines(m: Meal): UsedLine[] {
  return m.uses.map((use) => {
    const shown = use.need_milli === null ? null : showAmount({ amount_milli: Math.min(use.need_milli, use.have_milli ?? use.need_milli), unit: use.unit });
    return { use, amount: shown?.text, typed: shown?.typed ?? "piece", left: "still" };
  });
}
/** What is sent, or the name of the product whose amount cannot be read. An empty amount or 0 = nothing was used. */
export function cookedBody(m: Meal, lines: readonly UsedLine[], on: string): CookedBody | { wrong: string } {
  const used: CookedBody["used"] = [];
  for (const { use, amount, typed, left } of lines) {
    if (amount === undefined) {
      if (left !== "still") used.push({ packs: use.packs, left });
      continue;
    }
    if (/^0*([.,]0*)?$/.test(amount.trim())) continue;
    const read = readAmount(amount, typed);
    if (read === null) return { wrong: use.name };
    used.push({ packs: use.packs, amount_milli: read.amount_milli, unit: read.unit });
  }
  return { after: m.times_cooked, on, used };
}
