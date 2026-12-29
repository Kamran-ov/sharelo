import type { CategoryDefaults, CategoryNode, Described } from "../api";
import { firstLeaf, isPickableLeaf, pickableLeafNamed } from "./categories";
import type { FormValues } from "./expenseBody";
import { otherOf, whoFromDefault } from "./presets";
import { namedIds } from "./sharing";

// Ticket 069 §2, ADR 027: the add form's values are computed from layers, so a suggestion that
// arrives late gives the same form as one that was there from the start.

export const SPLIT_KEYS = ["who", "percent", "mode", "exactTexts", "sharesTexts", "subset"] as const;
export type SplitValues = Pick<FormValues, (typeof SPLIT_KEYS)[number]>;

export interface Layers {
  /** Touched in this form. Always wins. */
  hand: Partial<FormValues>;
  /** Read from the one-line field. */
  line: Partial<Pick<FormValues, "amountText" | "currency" | "description" | "date">>;
  /** "Add again": the expense it copies. */
  copied: Copied | null;
  /** What a fresh form starts with: today, and me, or what "Save and add another" kept. */
  start: { date: string; payerId: number };
}

export interface Copied {
  amountText: string;
  currency: string;
  description: string;
  payerId: number;
  /** null: not offered in the pickers any more. */
  category: number | null;
  /** null: its exact cents belong to another rate. */
  split: SplitValues | null;
}

export interface LayerContext {
  currency: string;
  memberIds: number[];
  tree: CategoryNode[];
  defaults: CategoryDefaults;
  /** The group's newest category, when known. */
  lastCategory: number | null;
  /** What this description was last filed as. */
  suggestion: Described | undefined;
}

export interface Resolved {
  v: FormValues;
  /** What "from last time" may say. */
  fromLastTime: { category: boolean; split: boolean };
  /** Last time's split exists but cannot be used for another amount. */
  splitLost: boolean;
}

/** One text, however it is spaced or capitalised. */
export const sameText = (a: string, b: string) => fold(a) === fold(b);
export const fold = (text: string) => text.trim().replace(/\s+/g, " ").toLowerCase();

export const plainSplit = (memberIds: number[]): SplitValues => ({ who: null, percent: 50, mode: "none", exactTexts: {}, sharesTexts: {}, subset: memberIds });

/** A remembered preset as the form's fields; null when the form cannot say it for this payer. */
export function splitFromPreset(split: Described["split"], payerId: number, memberIds: number[]): SplitValues | null {
  // 076: a split that names somebody without access is not for the next expense.
  if (!split || !namedIds(split.params).every((id) => memberIds.includes(id))) return null;
  const base = plainSplit(memberIds);
  const two = memberIds.length === 2;
  const params = split.params as Record<string, unknown>;
  switch (split.preset) {
    case "equal":
      return { ...base, who: two ? "half" : "equal" };
    case "personal":
      return { ...base, who: "personal", percent: 100 };
    case "full_for_other":
      // "All for Bea" means Bea: with Bea paying it would be her own expense.
      return two && params.other_id === otherOf(payerId, memberIds) ? { ...base, who: "all_other", percent: 0 } : null;
    case "percentage": {
      const points = (params.basis_points as Record<string, number> | undefined)?.[String(payerId)];
      return two && points !== undefined && points % 100 === 0 ? { ...base, who: "custom", percent: points / 100 } : null;
    }
    case "shares": {
      const shares = (params.shares ?? {}) as Record<string, number>;
      const named = memberIds.filter((id) => shares[String(id)] > 0);
      if (named.length === memberIds.length) return { ...base, mode: "shares", sharesTexts: Object.fromEntries(named.map((id) => [id, String(shares[String(id)])])) };
      return named.length > 0 && named.every((id) => shares[String(id)] === 1) ? { ...base, mode: "subset", subset: named } : null;
    }
    default:
      return null;
  }
}

const splitOf = (v: Partial<FormValues>): SplitValues | null =>
  v.mode === undefined ? null : (Object.fromEntries(SPLIT_KEYS.map((k) => [k, v[k]])) as unknown as SplitValues);

export function resolveLayers({ hand, line, copied, start }: Layers, ctx: LayerContext): Resolved {
  const { memberIds, tree } = ctx;
  const description = hand.description ?? line.description ?? copied?.description ?? "";
  const currency = hand.currency ?? line.currency ?? copied?.currency ?? ctx.currency;
  const payerId = hand.payerId ?? copied?.payerId ?? start.payerId;
  // Another description is another expense: its own suggestion answers again.
  const copy = copied && sameText(description, copied.description) ? copied : null;
  // A category chosen by hand brings its own default split, as before 069.
  const last = hand.category === undefined && !copy ? ctx.suggestion : undefined;

  const startCategory = (isPickableLeaf(tree, ctx.lastCategory) ? ctx.lastCategory : null) ?? pickableLeafNamed(tree, "General") ?? firstLeaf(tree) ?? 0;
  const category = hand.category ?? copy?.category ?? last?.category ?? startCategory;

  // Exact cents belong to the group currency; a foreign amount has no cents to share out yet.
  const usable = (s: SplitValues | null) => (s && !(s.mode === "exact" && currency !== ctx.currency) ? s : null);
  const byHand = usable(splitOf(hand));
  const remembered = last ? splitFromPreset(last.split, payerId, memberIds) : null;
  const split = byHand ?? usable(copy?.split ?? null) ?? remembered ?? { ...plainSplit(memberIds), ...whoFromDefault(ctx.defaults[String(category)], memberIds.length, payerId, memberIds) };

  return {
    v: {
      amountText: hand.amountText ?? line.amountText ?? copied?.amountText ?? "",
      currency,
      manualRate: hand.manualRate ?? "",
      description,
      category,
      date: hand.date ?? line.date ?? start.date,
      payerId,
      ...split,
      // Only by hand: a copy has another date, so the trip decides again (081).
      ...(typeof hand.perDay === "boolean" ? { perDay: hand.perDay } : {}),
    },
    fromLastTime: { category: !!last && last.category !== null, split: !byHand && remembered !== null },
    splitLost: memberIds.length > 1 && !byHand && ((!!last && remembered === null) || (!!copy && usable(copy.split) === null)),
  };
}

/** What was typed after `sent` left: a slow answer must not wipe the next expense (069 §6). */
export function typedSince(now: Partial<FormValues>, sent: Partial<FormValues>): Partial<FormValues> {
  const changed = (k: string) => now[k as keyof FormValues] !== sent[k as keyof FormValues];
  const split = SPLIT_KEYS.some(changed);
  const keep = (k: string) => ((SPLIT_KEYS as readonly string[]).includes(k) ? split : changed(k));
  return Object.fromEntries(Object.entries(now).filter(([k]) => keep(k)));
}

/** One edit of the form. Touching any part of the split keeps the whole split as it is shown. */
export function touch(hand: Partial<FormValues>, shown: FormValues, patch: Partial<FormValues>): Partial<FormValues> {
  const split = SPLIT_KEYS.some((k) => k in patch) ? splitOf(shown) : null;
  return { ...hand, ...split, ...patch };
}
