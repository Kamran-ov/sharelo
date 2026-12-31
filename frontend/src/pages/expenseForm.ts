import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";

import { api, ApiError, type CategoryDefaults, type CategoryNode, type Described, type ExpenseRow, type GroupDetail, type RateOut } from "../api";
import { isPickableLeaf } from "../lib/categories";
import { buildCreateBody, buildPatchBody, exactSum, parseRate, type FormValues } from "../lib/expenseBody";
import { localToday } from "../lib/dates";
import { fold, plainSplit, resolveLayers, sameText, touch, typedSince, type Copied, type Layers } from "../lib/formLayers";
import { centsToInput, convertWithRate, parseAmount } from "../lib/money";
import { useFormFiles, type FormFile } from "../components/Receipts";
import { isNoConnection, useOnline } from "../lib/connection";
import { detectPreset, otherOf, whoFromDefault } from "../lib/presets";
import { parseQuickLine } from "../lib/quickLine";
import { ENDED_MARK, endedOthers, sharingIds, splitGroup } from "../lib/sharing";
import { hasPerDay } from "../lib/trip";
import { CURRENCIES } from "./Groups";

// Ticket 052: the expense form's state and rules, shared by the phone sheet (ExpenseSheet) and the
// desktop side panel (desktop/ExpensePanel). Only markup differs between the two. Since 069 the add
// form's values are layers (`lib/formLayers.ts`): hand, line, copy, last time, default.

export interface SheetSubmit {
  values: FormValues;
  body: Record<string, unknown>;
  /** Only for add: what the pending row shows before the server answers. */
  foreignPreview: number | null;
  /** "Save and add another": keep the form open. */
  another: boolean;
  /** 070: the receipts chosen in the form; they are sent once the expense has its id. */
  files: FormFile[];
}

/** Resolves to false when the server refused, so the form can be sent again. */
export type OnSubmit = (s: SheetSubmit) => void | Promise<boolean | void>;

/** The form's reading of a stored expense, for editing it. */
export function editValues(group: GroupDetail, row: ExpenseRow): FormValues {
  const ids = splitGroup(group, row).members.map((m) => m.id);
  const payerId = row.payers[0]?.member ?? group.my_member_id ?? ids[0];
  const foreign = row.original_currency != null && row.original_currency !== group.currency && row.original_amount_cents != null;
  const detected = detectPreset(row.amount_cents, payerId, ids, row.splits);
  const exactTexts = Object.fromEntries(
    ids.map((id) => [id, centsToInput(row.splits.find((s) => s.member === id)?.owed_cents ?? 0)]), // money-input: exact-split fields
  );
  return {
    ...plainSplit(ids),
    amountText: centsToInput(foreign ? (row.original_amount_cents as number) : row.amount_cents),
    currency: foreign ? (row.original_currency as string) : group.currency,
    manualRate: "",
    description: row.description,
    category: row.category,
    date: row.date,
    payerId,
    who: detected?.who ?? null,
    percent: detected?.percent ?? 50,
    mode: detected ? "none" : "exact",
    exactTexts,
    perDay: row.per_day ?? null, // an answer saved on the device before 081 has none
  };
}

/** "Add again" (069 §5). A foreign expense's exact cents belong to its old rate, so they stay behind. */
export function copyOfRow(group: GroupDetail, row: ExpenseRow, tree: CategoryNode[]): Copied {
  const v = editValues(group, row);
  const { percent, mode, exactTexts, sharesTexts } = v;
  // 076: the copy is a new expense, so between those who share now. "Equally" and "only the payer" still say
  // something without a person who left; every other split was about them.
  const sharing = sharingIds(group);
  const left = splitGroup(group, row).members.some((m) => !sharing.includes(m.id));
  const payerLeft = !sharing.includes(v.payerId);
  const equal = v.who === "half" || v.who === "equal";
  const who = left && equal ? (sharing.length === 2 ? "half" : "equal") : v.who;
  const subset = left ? sharing : v.subset;
  const lost = left && !equal && (v.who !== "personal" || payerLeft);
  return {
    amountText: v.amountText,
    currency: v.currency,
    description: v.description,
    payerId: payerLeft ? (group.my_member_id ?? sharing[0]) : v.payerId,
    category: isPickableLeaf(tree, v.category) ? v.category : null,
    split: lost || (mode === "exact" && v.currency !== group.currency) ? null : { who, percent, mode, exactTexts, sharesTexts, subset },
  };
}

export interface ExpenseFormInput {
  group: GroupDetail;
  tree: CategoryNode[];
  defaults: CategoryDefaults;
  editing?: ExpenseRow;
  /** Values typed in a form that was refused: all of them count as set by hand. */
  draft?: Partial<FormValues>;
  /** 070: the files of a form that was refused. */
  draftFiles?: FormFile[];
  copyOf?: ExpenseRow;
  onSubmit: OnSubmit;
}

const NO_ROWS: Described[] = [];
const CHIPS = 6;

export function useExpenseForm({ group: whole, tree, defaults, editing, draft, draftFiles, copyOf, onSubmit }: ExpenseFormInput) {
  const receipts = useFormFiles(draftFiles);
  // 076: from here on `group.members` are the people this expense is split between.
  const group = useMemo(() => splitGroup(whole, editing), [whole, editing]);
  const today = localToday();
  const [hand, setHand] = useState<Partial<FormValues>>(draft ?? {});
  const [line, setLineText] = useState("");
  const [choice, setChoice] = useState<number | null>(null);
  const [copied, setCopied] = useState(() => (copyOf ? copyOfRow(whole, copyOf, tree) : null));
  const [start, setStart] = useState<Layers["start"]>({ date: today, payerId: group.my_member_id ?? group.members[0]?.id ?? 0 });
  const lineRef = useRef<HTMLInputElement>(null);

  // What was used before, newest first (069 §4). Matched here, so a known text needs no network.
  const known = useQuery({
    queryKey: ["descriptions", group.id],
    queryFn: () => api<Described[]>("GET", `/groups/${group.id}/descriptions/`),
    enabled: !editing,
    retry: false,
  });
  const rows = known.data ?? NO_ROWS;

  const codes = useMemo(() => [...new Set([group.currency, ...CURRENCIES])], [group.currency]);
  const read = parseQuickLine(line, { codes, today }, choice);
  const setLine = (text: string) => {
    setLineText(text);
    setChoice(null);
  };
  const lineLayer: Layers["line"] = {
    ...(read.cents !== null ? { amountText: centsToInput(read.cents) } : {}), // money-input: the amount field
    ...(read.currency ? { currency: read.currency } : {}),
    ...(read.description ? { description: read.description } : {}),
    ...(read.date ? { date: read.date } : {}),
  };
  const description = hand.description ?? lineLayer.description ?? copied?.description ?? "";
  const listed = rows.find((r) => sameText(r.description, description));

  // A text the list does not hold (older, or written another way) asks the server.
  const [typed, setTyped] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setTyped(description.trim()), 400);
    return () => clearTimeout(t);
  }, [description]);
  const asks = !editing && !listed && typed.length >= 3 && sameText(typed, description);
  const byText = useQuery({
    queryKey: ["descriptions", group.id, "text", fold(typed)],
    queryFn: () => api<Described[]>("GET", `/groups/${group.id}/descriptions/?text=${encodeURIComponent(typed)}`),
    enabled: asks && !known.isPending,
    retry: false,
  });

  const initial = useMemo(() => (editing ? editValues(whole, editing) : null), [whole, editing]);
  const resolved = resolveLayers(
    { hand, line: lineLayer, copied, start },
    {
      currency: group.currency,
      memberIds: group.members.map((m) => m.id),
      tree,
      defaults,
      lastCategory: rows[0]?.category ?? null,
      suggestion: listed ?? (asks ? byText.data?.[0] : undefined),
    },
  );
  const v: FormValues = initial ? { ...initial, ...hand } : resolved.v;
  const ids = group.members.map((m) => m.id);
  /** 076: a late bill paid by somebody whose access ended. "50/50" and the like are about the payer and one other
   *  person, so with such a payer only "equally" (between those who share) and "payer only" are offered. */
  const paidByEnded = (id: number) => !ids.includes(id);
  const two = ids.length === 2 && !paidByEnded(v.payerId);
  const set = (patch: Partial<FormValues>) => {
    const { payerId } = patch;
    if (payerId !== undefined && paidByEnded(payerId) !== paidByEnded(v.payerId) && patch.who === undefined && v.mode === "none" && v.who !== "personal")
      patch = { ...patch, who: ids.length === 2 && !paidByEnded(payerId) ? "half" : "equal" };
    setHand((cur) => touch(cur, v, patch));
  };
  // 036: a solo group is a personal tracker — amount, description, category, date (+ currency).
  const solo = group.is_solo;
  const nameOf = (id: number) => (id === group.my_member_id ? "Me" : (whole.members.find((m) => m.id === id)?.display_name ?? "?"));
  const ended = endedOthers(group);
  const payerIds = [...ids, ...ended.map((m) => m.id)];
  const payerName = (id: number) => (ended.some((m) => m.id === id) ? `${nameOf(id)} (${ENDED_MARK})` : nameOf(id));
  const otherName = nameOf(otherOf(v.payerId, ids));
  const counts = useMemo(() => {
    const out = new Map<number, number>();
    for (const r of rows) if (r.category !== null) out.set(r.category, (out.get(r.category) ?? 0) + 1);
    return out;
  }, [rows]);
  const chips = editing ? [] : rows.filter((r) => fold(r.description).includes(fold(description)) && !sameText(r.description, description)).slice(0, CHIPS);
  const categoryName = tree.flatMap((p) => p.children.map((k) => ({ ...k, parent: p.name }))).find((k) => k.id === v.category);

  const foreign = v.currency !== group.currency;
  const cents = parseAmount(v.amountText);
  // 039: an edit keeps the stored rate while currency and date are unchanged (the service does
  // the same), so the preview uses it; a changed date converts at that day's rate.
  const storedRate = editing && initial && foreign && v.date === initial.date && v.currency === initial.currency ? (editing.rate_used ?? null) : null;
  const lookup = foreign && storedRate === null;
  const rateQuery = useQuery({
    queryKey: ["rate", group.id, v.currency, v.date],
    queryFn: () => api<RateOut>("GET", `/groups/${group.id}/rate/?currency=${v.currency}&date=${v.date}`),
    enabled: lookup,
    retry: false,
  });
  const noRate = rateQuery.error instanceof ApiError && rateQuery.error.code === "no_rate";
  const manual = parseRate(v.manualRate);
  // 073: without a connection the server converts when the expense arrives, at the rate of its date.
  const online = useOnline();
  const unreachable = rateQuery.error instanceof ApiError && isNoConnection(rateQuery.error.status, rateQuery.error.code);
  const later = lookup && !rateQuery.data && !noRate && (!online || unreachable);
  const rate = storedRate ?? (lookup && rateQuery.data ? rateQuery.data.rate : noRate && !editing ? manual : null);
  const preview = foreign && cents !== null && rate ? convertWithRate(cents, rate) : null;

  const pickCategory = (category: number) => {
    if (!editing) return set({ category });
    const next = whoFromDefault(defaults[String(category)], ids.length, v.payerId, ids);
    set({ category, who: next.who, percent: next.percent, mode: "none" });
  };

  const exactOk = v.mode !== "exact" || (cents !== null && exactSum(v, group) === cents);
  const subsetOk = v.mode !== "subset" || v.subset.length > 0;
  const rateOk = !foreign || editing !== undefined || rate !== null || later;
  const valid = cents !== null && v.description.trim() !== "" && exactOk && subsetOk && rateOk && v.category > 0;
  const multiPayer = (editing?.payers.length ?? 0) > 1;

  /** The request this form sends now, or null while it is not valid (the one body builder for
   *  the phone sheet and the desktop panel, 052). */
  const toSubmit = (another: boolean): SheetSubmit | null => {
    if (!valid) return null;
    const body = initial ? buildPatchBody(v, initial, group) : buildCreateBody(v, group, noRate ? manual : null);
    return { values: v, body, foreignPreview: preview, another, files: receipts.files };
  };

  // One request per form at a time (069 §7). A ref, not state: a second tap can arrive before React
  // has rendered the disabled button. Refused → open again; saved → the form is gone or emptied.
  const locked = useRef(false);
  const submit = async (another = false) => {
    const next = locked.current ? null : toSubmit(another);
    if (!next) return;
    locked.current = true;
    try {
      const saved = await onSubmit(next);
      if (another && saved !== false) {
        setHand((now) => typedSince(now, hand));
        setLineText((now) => (now === line ? "" : now));
        setChoice(null);
        setCopied(null);
        receipts.clear(next.files);
        setStart({ date: v.date, payerId: v.payerId });
        lineRef.current?.focus();
      }
    } finally {
      locked.current = false;
    }
  };

  return {
    v,
    set,
    /** 076: who it is split between, and the names that are only there on purpose. */
    people: group,
    ended,
    payerIds,
    payerName,
    ids,
    two,
    solo,
    nameOf,
    otherName,
    counts,
    chips,
    codes,
    categoryName,
    foreign,
    cents,
    lookup,
    rateQuery,
    noRate,
    /** 073: no connection, so there is no preview; the server converts. */
    later,
    preview,
    pickCategory,
    /** 069: the one-line field, how it was read, and what came from last time. */
    line: { text: line, setText: setLine, read, choose: setChoice, ref: lineRef },
    fromLastTime: editing ? null : resolved.fromLastTime,
    splitLost: !editing && resolved.splitLost,
    valid,
    multiPayer,
    /** 081: only a trip with a first day counts per day. */
    perDayShown: hasPerDay(whole),
    receipts,
    submit,
  };
}
