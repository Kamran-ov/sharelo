import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";

import { api, ApiError, type CategoryDefaults, type CategoryNode, type ExpenseRow, type GroupDetail, type MerchantMemory, type RateOut } from "../api";
import { buildCreateBody, buildPatchBody, exactSum, parseRate, type FormValues } from "../lib/expenseBody";
import { localToday } from "../lib/dates";
import { centsToInput, convertWithRate, parseAmount } from "../lib/money";
import { descriptionSuggestions, detectPreset, otherOf, whoFromDefault } from "../lib/presets";
import { firstLeaf, isPickableLeaf, pickableLeafNamed } from "../lib/categories";

// Ticket 052: the expense form's state and rules, shared by the phone sheet (ExpenseSheet) and the
// desktop side panel (desktop/ExpensePanel). Only markup differs between the two.

export interface SheetSubmit {
  values: FormValues;
  body: Record<string, unknown>;
  /** Only for add: what the pending row shows before the server answers. */
  foreignPreview: number | null;
}

function countsOf(rows: ExpenseRow[]) {
  const counts = new Map<number, number>();
  for (const r of rows) counts.set(r.category, (counts.get(r.category) ?? 0) + 1);
  return counts;
}

export function initialValues(
  group: GroupDetail,
  recent: ExpenseRow[],
  tree: CategoryNode[],
  defaults: CategoryDefaults,
  editing?: ExpenseRow,
): FormValues {
  const ids = group.members.map((m) => m.id);
  const blank = { exactTexts: {}, sharesTexts: {}, subset: ids, mode: "none" as const };
  if (editing) {
    const payerId = editing.payers[0]?.member ?? group.my_member_id ?? ids[0];
    const foreign = editing.original_currency != null && editing.original_currency !== group.currency && editing.original_amount_cents != null;
    const detected = detectPreset(editing.amount_cents, payerId, ids, editing.splits);
    const exactTexts = Object.fromEntries(
      ids.map((id) => [id, centsToInput(editing.splits.find((s) => s.member === id)?.owed_cents ?? 0)]), // money-input: exact-split fields
    );
    return {
      ...blank,
      amountText: centsToInput(foreign ? (editing.original_amount_cents as number) : editing.amount_cents),
      currency: foreign ? (editing.original_currency as string) : group.currency,
      manualRate: "",
      description: editing.description,
      category: editing.category,
      date: editing.date,
      payerId,
      who: detected?.who ?? null,
      percent: detected?.percent ?? 50,
      mode: detected ? "none" : "exact",
      exactTexts,
    };
  }
  const general = pickableLeafNamed(tree, "General");
  const last = recent[0]?.category;
  const category = (isPickableLeaf(tree, last) ? last : undefined) ?? general ?? firstLeaf(tree) ?? 0;
  const { who, percent } = whoFromDefault(defaults[String(category)], ids.length, group.my_member_id ?? ids[0]);
  return {
    ...blank,
    amountText: "",
    currency: group.currency,
    manualRate: "",
    description: "",
    category,
    date: localToday(),
    payerId: group.my_member_id ?? ids[0],
    who,
    percent,
  };
}

export interface ExpenseFormInput {
  group: GroupDetail;
  recent: ExpenseRow[];
  tree: CategoryNode[];
  defaults: CategoryDefaults;
  editing?: ExpenseRow;
  draft?: FormValues;
}

export function useExpenseForm({ group, recent, tree, defaults, editing, draft }: ExpenseFormInput) {
  const initial = useMemo(() => initialValues(group, recent, tree, defaults, editing), [group, recent, tree, defaults, editing]);
  const [v, setV] = useState<FormValues>(draft ?? initial);
  const set = (patch: Partial<FormValues>) => setV((cur) => ({ ...cur, ...patch }));

  const ids = group.members.map((m) => m.id);
  const two = ids.length === 2;
  // 036: a solo group is a personal tracker — amount, description, category, date (+ currency).
  const solo = group.is_solo;
  const nameOf = (id: number) => (id === group.my_member_id ? "Me" : (group.members.find((m) => m.id === id)?.display_name ?? "?"));
  const otherName = nameOf(otherOf(v.payerId, ids));
  const counts = useMemo(() => countsOf(recent), [recent]);
  const suggestions = useMemo(() => descriptionSuggestions(recent), [recent]);
  const categoryName = tree.flatMap((p) => p.children.map((k) => ({ ...k, parent: p.name }))).find((k) => k.id === v.category);

  const foreign = v.currency !== group.currency;
  const cents = parseAmount(v.amountText);
  // 039: an edit keeps the stored rate while currency and date are unchanged (the service does
  // the same), so the preview uses it; a changed date converts at that day's rate.
  const storedRate = editing && foreign && v.date === initial.date && v.currency === initial.currency ? (editing.rate_used ?? null) : null;
  const lookup = foreign && storedRate === null;
  const rateQuery = useQuery({
    queryKey: ["rate", group.id, v.currency, v.date],
    queryFn: () => api<RateOut>("GET", `/groups/${group.id}/rate/?currency=${v.currency}&date=${v.date}`),
    enabled: lookup,
    retry: false,
  });
  const noRate = rateQuery.error instanceof ApiError && rateQuery.error.code === "no_rate";
  const manual = parseRate(v.manualRate);
  const rate = storedRate ?? (lookup && rateQuery.data ? rateQuery.data.rate : noRate && !editing ? manual : null);
  const preview = foreign && cents !== null && rate ? convertWithRate(cents, rate) : null;

  const applyCategory = (category: number) => {
    const next = whoFromDefault(defaults[String(category)], ids.length, v.payerId);
    set({ category, who: next.who, percent: next.percent, mode: "none" });
  };
  const pickCategory = (category: number) => {
    applyCategory(category);
    setHandPicked(true);
    setFromHistory(false);
  };

  // A known shop (030) pre-selects its category; the key rule lives on the server, so the sheet
  // only asks. A category picked by hand in this sheet always wins.
  const [handPicked, setHandPicked] = useState(false);
  const [fromHistory, setFromHistory] = useState(false);
  const [typed, setTyped] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setTyped(v.description.trim()), 400);
    return () => clearTimeout(t);
  }, [v.description]);
  const known = useQuery({
    queryKey: ["merchants", group.id, "lookup", typed],
    queryFn: () => api<MerchantMemory[]>("GET", `/groups/${group.id}/merchants/?text=${encodeURIComponent(typed)}`),
    enabled: !editing && !handPicked && typed.length >= 3,
    retry: false,
  });
  const hit = !editing && !handPicked && typed.length >= 3 ? known.data?.[0] : undefined;
  useEffect(() => {
    if (!hit) return;
    if (hit.category !== v.category) applyCategory(hit.category);
    setFromHistory(true);
  }, [hit?.id, hit?.category]);

  const exactOk = v.mode !== "exact" || (cents !== null && exactSum(v, group) === cents);
  const subsetOk = v.mode !== "subset" || v.subset.length > 0;
  const rateOk = !foreign || editing !== undefined || rate !== null;
  const valid = cents !== null && v.description.trim() !== "" && exactOk && subsetOk && rateOk && v.category > 0;
  const multiPayer = (editing?.payers.length ?? 0) > 1;

  /** The request this form sends now, or null while it is not valid (the one body builder for
   *  the phone sheet and the desktop panel, 052). */
  const toSubmit = (): SheetSubmit | null => {
    if (!valid) return null;
    const body = editing ? buildPatchBody(v, initial, group) : buildCreateBody(v, group, noRate ? manual : null);
    return { values: v, body, foreignPreview: preview };
  };

  return {
    v,
    set,
    initial,
    ids,
    two,
    solo,
    nameOf,
    otherName,
    counts,
    suggestions,
    categoryName,
    foreign,
    cents,
    lookup,
    rateQuery,
    noRate,
    preview,
    pickCategory,
    handPicked,
    setHandPicked,
    fromHistory,
    valid,
    multiPayer,
    toSubmit,
  };
}
