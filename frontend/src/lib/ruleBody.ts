import { parseAmount } from "./money";
import { otherOf, toApiPreset, type Who } from "./presets";
import type { Schedule } from "./recurrence";
import { namedIds } from "./sharing";

/** Everything the rule sheet holds; pure data so the request body is testable without a DOM. */
export interface RuleValues {
  amountText: string;
  description: string;
  category: number;
  payerId: number;
  /** null = the stored split (exact/shares) cannot be shown here and is kept unless touched. */
  who: Who | null;
  percent: number;
  frequency: "monthly" | "yearly";
  day: number;
  month: number;
  startDate: string;
  endDate: string;
}

export interface RuleLike extends Schedule {
  id: number;
  description: string;
  amount_cents: number;
  payer: number;
  split_type: string;
  split_params: Record<string, unknown>;
  category: number;
  start_date: string;
  next_date: string;
  end_date: string | null;
  paused: boolean;
  /** 076: whose ended access made the app pause it. */
  paused_for?: number | null;
}

export const scheduleOf = (v: RuleValues): Schedule => ({
  frequency: v.frequency,
  day_of_month: v.day,
  month: v.frequency === "yearly" ? v.month : null,
});

/** The form's choice → the rule's split_type + split_params (the service form, not the expense presets). */
export function ruleSplit(who: Who, payerId: number, ids: number[], percent: number) {
  const preset = toApiPreset(who, payerId, ids, percent);
  if (who === "half") return { split_type: "equal", split_params: {} };
  if (who === "custom") {
    const other = otherOf(payerId, ids);
    return { split_type: "percentage", split_params: { basis_points: { [payerId]: percent * 100, [other]: (100 - percent) * 100 } } };
  }
  return { split_type: preset.preset, split_params: preset.params ?? {} };
}

/** Read-side only: stored rule split → the sheet's choice, or null when the sheet cannot show it. */
export function whoOfRule(rule: Pick<RuleLike, "split_type" | "split_params" | "payer">, memberCount: number, memberIds?: number[]): { who: Who; percent: number } | null {
  // 076: with somebody whose access ended in it, the form would show another person instead.
  if (memberIds && !namedIds(rule.split_params).every((id) => memberIds.includes(id))) return null;
  if (rule.split_type === "equal") return { who: memberCount === 2 ? "half" : "equal", percent: 50 };
  if (rule.split_type === "personal") return { who: "personal", percent: 100 };
  if (rule.split_type === "full_for_other" && memberCount === 2) return { who: "all_other", percent: 0 };
  const bp = (rule.split_params.basis_points as Record<string, number> | undefined)?.[String(rule.payer)];
  if (rule.split_type === "percentage" && memberCount === 2 && typeof bp === "number" && bp % 500 === 0) return { who: "custom", percent: bp / 100 };
  return null;
}

export function splitText(rule: Pick<RuleLike, "split_type" | "split_params" | "payer">, memberCount: number, memberIds?: number[]): string {
  const w = whoOfRule(rule, memberCount, memberIds);
  switch (w?.who) {
    case "half":
      return "50/50";
    case "equal":
      return memberCount === 1 ? "personal" : "equal";
    case "personal":
      return "personal";
    case "all_other":
      return "all for the other";
    case "custom":
      return `${w.percent}% / ${100 - w.percent}%`;
    default:
      return "custom split";
  }
}

/**
 * `solo` (036): the server fixes payer and split in a one-member group and refuses either.
 * `draft` (066): a new rule from a found payment; a split the form cannot show is sent as it came.
 */
export function ruleBody(v: RuleValues, ids: number[], solo = false, draft?: Pick<RuleLike, "split_type" | "split_params">): Record<string, unknown> {
  const sched = scheduleOf(v);
  const split = v.who !== null ? ruleSplit(v.who, v.payerId, ids, v.percent) : draft ? { split_type: draft.split_type, split_params: draft.split_params } : {};
  return {
    description: v.description.trim(),
    amount_cents: parseAmount(v.amountText) ?? 0,
    ...(solo ? {} : { payer: v.payerId }),
    category: v.category,
    ...(solo ? {} : split),
    frequency: sched.frequency,
    day_of_month: sched.day_of_month,
    month: sched.month,
    start_date: v.startDate,
    end_date: v.endDate === "" ? null : v.endDate,
  };
}

/** PATCH body: only what changed, so an amount edit cannot reschedule the rule. A payer change restates the split. */
export function rulePatchBody(v: RuleValues, initial: RuleValues, ids: number[], solo = false): Record<string, unknown> {
  const full = ruleBody(v, ids, solo);
  const before = ruleBody(initial, ids, solo);
  const splitTouched = v.who !== initial.who || v.percent !== initial.percent || v.payerId !== initial.payerId;
  const body: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(full)) {
    if (key === "split_type" || key === "split_params") {
      if (splitTouched && v.who !== null) body[key] = value;
    } else if (JSON.stringify(value) !== JSON.stringify(before[key])) body[key] = value;
  }
  return body;
}

/** The generated API type is loose about optional fields; the page works with this normalised shape. */
export function toRuleLike(r: {
  id: number;
  description: string;
  amount_cents: number;
  payer: number;
  split_type: string;
  split_params?: unknown;
  category: number;
  frequency: "monthly" | "yearly";
  day_of_month: number;
  month?: number | null;
  start_date: string;
  next_date: string;
  end_date?: string | null;
  paused?: boolean;
  paused_for?: number | null;
}): RuleLike {
  return {
    ...r,
    split_params: (r.split_params ?? {}) as Record<string, unknown>,
    month: r.month ?? null,
    end_date: r.end_date ?? null,
    paused: r.paused ?? false,
  };
}
