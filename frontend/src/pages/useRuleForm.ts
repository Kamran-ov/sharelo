import { useMemo, useState } from "react";

import type { CategoryNode, GroupDetail } from "../api";
import { localToday } from "../lib/dates";
import { centsToInput, parseAmount } from "../lib/money";
import { nextOccurrences } from "../lib/recurrence";
import { ruleBody, rulePatchBody, scheduleOf, whoOfRule, type RuleLike, type RuleValues } from "../lib/ruleBody";
import { sharingIds } from "../lib/sharing";
import { firstLeaf, pickableLeafNamed } from "../lib/categories";

// Ticket 053: the rule form's state, checks, preview and request body, shared by the phone
// RuleSheet and the desktop rule panel, so both send the same body for the same input.

/** `editing` is a stored rule, or a found payment's draft shaped like one (066). */
export function initialRuleValues(group: GroupDetail, tree: CategoryNode[], editing?: RuleLike): RuleValues {
  const ids = sharingIds(group);
  if (editing) {
    const split = whoOfRule(editing, ids.length, ids);
    return {
      amountText: centsToInput(editing.amount_cents),
      description: editing.description,
      category: editing.category,
      payerId: editing.payer || (group.my_member_id ?? ids[0]),
      who: split?.who ?? null,
      percent: split?.percent ?? 50,
      frequency: editing.frequency,
      day: editing.day_of_month,
      month: editing.month ?? 1,
      startDate: editing.start_date,
      endDate: editing.end_date ?? "",
    };
  }
  const general = pickableLeafNamed(tree, "General");
  const today = localToday();
  return {
    amountText: "",
    description: "",
    category: general ?? firstLeaf(tree) ?? 0,
    payerId: group.my_member_id ?? ids[0],
    who: ids.length === 2 ? "half" : "equal",
    percent: 50,
    frequency: "monthly",
    day: Number(today.slice(8, 10)),
    month: Number(today.slice(5, 7)),
    startDate: today,
    endDate: "",
  };
}

/** The PATCH body for one field changed on a stored rule (desktop inline edit): the same
 *  `rulePatchBody` the form sends, so only that field travels. */
export function ruleFieldPatch(group: GroupDetail, tree: CategoryNode[], rule: RuleLike, patch: Partial<RuleValues>): Record<string, unknown> {
  const initial = initialRuleValues(group, tree, rule);
  return rulePatchBody({ ...initial, ...patch }, initial, sharingIds(group), group.is_solo);
}

export function useRuleForm(group: GroupDetail, tree: CategoryNode[], editing?: RuleLike, draft?: RuleLike) {
  const initial = useMemo(() => initialRuleValues(group, tree, editing ?? draft), [group, tree, editing, draft]);
  const [v, setV] = useState<RuleValues>(initial);
  const set = (patch: Partial<RuleValues>) => setV((cur) => ({ ...cur, ...patch }));

  const ids = sharingIds(group);
  const two = ids.length === 2;
  // 076: a paused rule still shows its payer whose access ended, so that somebody else can be chosen.
  const payerIds = ids.includes(v.payerId) ? ids : [...ids, v.payerId];
  const solo = group.is_solo; // 036: payer and split are fixed by the server

  const nameOf = (id: number) => (id === group.my_member_id ? "Me" : (group.members.find((m) => m.id === id)?.display_name ?? "?"));
  const categoryName = tree.flatMap((p) => p.children.map((k) => ({ ...k, parent: p.name }))).find((k) => k.id === v.category);

  const cents = parseAmount(v.amountText);
  const dayOk = Number.isInteger(v.day) && v.day >= 1 && v.day <= 31;
  const endOk = v.endDate === "" || v.endDate >= v.startDate;
  const valid = cents !== null && v.description.trim() !== "" && v.category > 0 && dayOk && v.startDate !== "" && endOk;

  // The server moves the cursor to the first occurrence on or after max(next_date, today) after a schedule
  // change, and leaves it alone otherwise; a new rule starts at its start date.
  const sched = scheduleOf(v);
  const scheduleChanged = editing
    ? JSON.stringify(sched) !== JSON.stringify(scheduleOf(initial)) || v.startDate !== initial.startDate
    : true;
  const from = !editing ? v.startDate : scheduleChanged ? (editing.next_date > localToday() ? editing.next_date : localToday()) : editing.next_date;
  const preview = dayOk && v.startDate !== "" ? nextOccurrences(sched, from, 3) : [];

  const body = (): Record<string, unknown> => (editing ? rulePatchBody(v, initial, ids, solo) : ruleBody(v, ids, solo, draft));

  return { v, set, initial, ids, payerIds, two, solo, nameOf, categoryName, cents, dayOk, endOk, valid, preview, body };
}
