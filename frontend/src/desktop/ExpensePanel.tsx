import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

import type { CategoryDefaults, CategoryNode, ExpenseRow, GroupDetail } from "../api";
import { Button, ErrorText, LoadFailure, segItem } from "../components/ui";
import { useNeedsInternet } from "../components/Offline";
import { shortDay } from "../lib/dates";
import type { FormValues } from "../lib/expenseBody";
import { exactSum } from "../lib/expenseBody";
import { formatMoney } from "../lib/money";
import { otherOf, type Who } from "../lib/presets";
import { useExpenseForm, type OnSubmit } from "../pages/expenseForm";
import PerDayField from "../components/PerDayField";
import { LastTimeNote, QuickLineField, WhoHowPicker } from "../components/QuickAdd";
import { NewReceipts, StoredReceipts, type FormFile } from "../components/Receipts";
import CategoryCombo from "./ui/CategoryCombo";
import Dialog from "./ui/Dialog";
import SidePanel from "./ui/SidePanel";

const FIELD = "h-10 w-full min-w-0 rounded-sm border border-line bg-card px-3 text-md text-ink";
const LABEL = "flex flex-col gap-1 text-sm text-muted";

type Segment = { key: string; label: string; on: boolean; disabled?: boolean; pick: () => void };

/**
 * Add / edit expense on desktop (052): every field at once in the side panel, the same form
 * state and request body as the phone sheet (`useExpenseForm`). Ctrl/Cmd+Enter saves, Esc closes,
 * Delete asks in a Dialog.
 */
export default function ExpensePanel({
  group,
  tree,
  defaults,
  editing,
  draft,
  draftFiles,
  copyOf,
  error: failure,
  busy: working,
  onSubmit,
  onDelete,
  onAddAgain,
  notice,
  onClose,
  before,
  after,
  focusField,
  waiting = false,
}: {
  group: GroupDetail;
  tree: CategoryNode[];
  defaults: CategoryDefaults;
  editing?: ExpenseRow;
  draft?: Partial<FormValues>;
  draftFiles?: FormFile[];
  /** 069 "Add again": the expense whose values the new one starts with. */
  copyOf?: ExpenseRow;
  error?: string | null;
  busy?: boolean;
  onSubmit: OnSubmit;
  onDelete?: () => void;
  onAddAgain?: () => void;
  /** The "Saved" notice with Undo, inside the panel so that it never covers Save. */
  notice?: ReactNode;
  onClose: () => void;
  /** Shown above the fields (the group choice when adding outside a group). */
  before?: ReactNode;
  /** Shown below the fields (053: the table's Details block for the opened expense). */
  after?: ReactNode;
  /** 057: a table cell that cannot edit in place opens the panel at this field. */
  focusField?: "payer" | "split";
  /** 073: an expense that waits on this device. All fields as for a new one, plus Delete. */
  waiting?: boolean;
}) {
  // 073: only a new expense can wait; changing a stored one needs the server.
  const needsInternet = useNeedsInternet();
  const blocked = editing ? needsInternet : null;
  const error = failure ?? blocked;
  const busy = working || blocked !== null;
  const form = useExpenseForm({ group, tree, defaults, editing, draft, draftFiles, copyOf, onSubmit });
  const { v, set, ids, payerIds, payerName, two, solo, nameOf, otherName, foreign, cents, lookup, rateQuery, noRate, later, preview, codes, valid, multiPayer } = form;
  const [confirmDelete, setConfirmDelete] = useState(false);
  const payerRef = useRef<HTMLSelectElement>(null);
  const splitRef = useRef<HTMLFieldSetElement>(null);
  useEffect(() => {
    const target = focusField === "payer" ? payerRef.current : focusField === "split" ? splitRef.current?.querySelector<HTMLElement>("button[aria-pressed='true'], button") : null;
    if (!target) return;
    target.scrollIntoView?.({ block: "center" });
    target.focus();
  }, [focusField]);
  const title = waiting ? "Waiting expense" : editing ? "Edit expense" : "Add expense";

  const save = () => {
    if (!busy) void form.submit();
  };
  const keys = (e: KeyboardEvent) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      save();
    }
  };

  const deleteDialog = confirmDelete && onDelete && (
    <Dialog title="Delete this expense?" confirmLabel="Delete for good" danger busy={busy} onConfirm={onDelete} onCancel={() => setConfirmDelete(false)}>
      {editing?.description ?? v.description}
    </Dialog>
  );
  const deleteButton = (editing || waiting) && onDelete && (
    <Button variant="danger" disabled={blocked !== null} onClick={() => setConfirmDelete(true)}>
      Delete
    </Button>
  );

  if (multiPayer && editing) {
    return (
      <SidePanel title={title} onClose={onClose} footer={<div className="flex justify-end">{deleteButton}</div>}>
        {notice}
        <p className="mb-4 break-words">{editing.description}</p>
        <p role="note" className="rounded-md bg-sunken p-3 text-sm">
          multiple payers — edit not supported yet
        </p>
        <div className="mt-6">
          <StoredReceipts groupId={group.id} group={group} row={editing} desktop />
        </div>
        {after}
        {deleteDialog}
      </SidePanel>
    );
  }

  const preset = (who: Who, label: string): Segment => ({ key: who, label, on: v.who === who && v.mode === "none", pick: () => set({ who, mode: "none" }) });
  const segments: Segment[] = [
    ...(two
      ? [preset("half", "50/50"), preset("personal", "Payer only"), preset("all_other", `All ${otherName}`), preset("custom", "Custom %")]
      : [preset("equal", "Equal among everyone"), preset("personal", "Payer only")]),
    { key: "exact", label: "Exact amounts", on: v.mode === "exact", disabled: foreign, pick: () => set({ mode: "exact" }) },
    { key: "shares", label: "Shares", on: v.mode === "shares", pick: () => set({ mode: "shares" }) },
    { key: "subset", label: "Equal among some", on: v.mode === "subset", pick: () => set({ mode: "subset" }) },
  ];

  const footer = (
    <div className="space-y-3">
      {error && <ErrorText>{error}</ErrorText>}
      <div className="flex items-center justify-between gap-3">
        <span className="text-xs text-muted">Ctrl/⌘ + Enter to save · Esc to close</span>
        <span className="flex shrink-0 flex-wrap justify-end gap-2">
          {deleteButton}
          {editing && onAddAgain && <Button onClick={onAddAgain}>Add again</Button>}
          {!editing && !waiting && (
            <Button className="min-h-10" disabled={!valid || busy} onClick={() => void form.submit(true)}>
              Save and add another
            </Button>
          )}
          <Button type="submit" form="expense-panel-form" variant="primary" className="min-h-10" disabled={!valid || busy}>
            Save
          </Button>
        </span>
      </div>
    </div>
  );

  return (
    <SidePanel title={title} onClose={onClose} footer={footer}>
      <form
        id="expense-panel-form"
        onKeyDown={keys}
        onSubmit={(e) => {
          e.preventDefault();
          save();
        }}
        className="grid grid-cols-2 gap-x-4 gap-y-4"
      >
        {notice && <div className="col-span-2">{notice}</div>}
        {before && <div className="col-span-2">{before}</div>}
        {!editing && !waiting && (
          <div className="col-span-2">
            <QuickLineField form={form} className={FIELD} />
          </div>
        )}
        {!solo && (
          <div className="col-span-2">
            <WhoHowPicker group={form.people} v={v} set={set} />
          </div>
        )}
        {!editing && (
          <div className="col-span-2 empty:hidden">
            <LastTimeNote form={form} />
          </div>
        )}
        <label className={LABEL}>
          Amount ({v.currency})
          <input
            className={`${FIELD} text-right tabular-nums`}
            inputMode="decimal"
            autoFocus={!!editing && !focusField}
            value={v.amountText}
            onChange={(e) => set({ amountText: e.target.value })}
            aria-invalid={v.amountText !== "" && cents === null}
          />
        </label>
        <label className={LABEL}>
          Currency
          <select className={FIELD} value={v.currency} disabled={!!editing} onChange={(e) => set({ currency: e.target.value, mode: v.mode === "exact" ? "none" : v.mode })}>
            {codes.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </label>
        {foreign && cents !== null && (
          <p className="col-span-2 text-sm text-muted" data-testid="converted">
            {later ? `Converted when it is sent, at the rate of ${shortDay(v.date)}.` : preview !== null ? `≈ ${formatMoney(preview)} ${group.currency}` : lookup && rateQuery.isPending ? "Looking up the rate…" : ""}
          </p>
        )}
        {foreign && rateQuery.isError && !noRate && !later && !editing && (
          <LoadFailure className="col-span-2" label="the exchange rate" error={rateQuery.error} retrying={rateQuery.isFetching} onRetry={() => void rateQuery.refetch()} />
        )}
        {foreign && noRate && !editing && (
          <label className="col-span-2 block">
            <p role="alert" className="break-words text-sm text-danger">
              No rate for {v.currency} on {v.date}. Enter one ({group.currency} per 1 {v.currency}).
            </p>
            <input className={FIELD} inputMode="decimal" aria-label="Manual rate" value={v.manualRate} onChange={(e) => set({ manualRate: e.target.value })} />
          </label>
        )}

        <label className={`${LABEL} col-span-2`}>
          Description
          <input className={FIELD} value={v.description} onChange={(e) => set({ description: e.target.value })} />
        </label>

        <div className={LABEL}>
          <span aria-hidden="true">Category</span>
          <CategoryCombo tree={tree} value={v.category || null} className={FIELD} label="Category" onChange={(id) => form.pickCategory(id)} />
        </div>
        <label className={LABEL}>
          Date
          <input type="date" className={FIELD} value={v.date} onChange={(e) => set({ date: e.target.value })} />
        </label>

        {!solo && (
          <label className={`${LABEL} col-span-2`}>
            Who paid
            <select ref={payerRef} className={FIELD} value={v.payerId} onChange={(e) => set({ payerId: Number(e.target.value) })}>
              {payerIds.map((id) => (
                <option key={id} value={id}>
                  {payerName(id)}
                </option>
              ))}
            </select>
          </label>
        )}

        {!solo && (
          <fieldset ref={splitRef} className="col-span-2 space-y-3">
            <legend className="mb-1 text-sm text-muted">Split</legend>
            <div className="grid grid-cols-4 gap-1 rounded-md bg-sunken p-1" role="group" aria-label="Split type">
              {segments.map((s) => (
                <button key={s.key} type="button" aria-pressed={s.on} disabled={s.disabled} className={`${segItem(s.on)} min-h-10 text-sm`} onClick={s.pick}>
                  {s.label}
                </button>
              ))}
            </div>
            {v.who === null && v.mode === "exact" && <p className="text-sm text-muted">Custom split — edit the amounts below</p>}
            {two && v.who === "custom" && v.mode === "none" && (
              <label className="block">
                <span className="text-sm text-muted">
                  {nameOf(v.payerId)} {v.percent}% · {nameOf(otherOf(v.payerId, ids))} {100 - v.percent}%
                </span>
                <input type="range" className="w-full" min={0} max={100} step={5} value={v.percent} onChange={(e) => set({ percent: Number(e.target.value) })} aria-label="Payer's percent" />
              </label>
            )}
            {v.mode === "exact" && (
              <div className="grid grid-cols-2 gap-3">
                {[...form.people.members, ...form.ended].map((m) => (
                  <label key={m.id} className={LABEL}>
                    {payerName(m.id)}
                    <input className={`${FIELD} text-right tabular-nums`} inputMode="decimal" aria-label={`Exact ${m.display_name}`} value={v.exactTexts[m.id] ?? ""} onChange={(e) => set({ exactTexts: { ...v.exactTexts, [m.id]: e.target.value } })} />
                  </label>
                ))}
                <p className="col-span-2 text-sm text-muted">{cents === null ? "" : `Remaining ${formatMoney(cents - exactSum(v, form.people))}`}</p>
              </div>
            )}
            {v.mode === "shares" && (
              <div className="grid grid-cols-2 gap-3">
                {[...form.people.members, ...form.ended].map((m) => (
                  <label key={m.id} className={LABEL}>
                    {payerName(m.id)}
                    <input className={`${FIELD} text-right tabular-nums`} inputMode="numeric" aria-label={`Shares ${m.display_name}`} value={v.sharesTexts[m.id] ?? ""} onChange={(e) => set({ sharesTexts: { ...v.sharesTexts, [m.id]: e.target.value } })} />
                  </label>
                ))}
              </div>
            )}
            {v.mode === "subset" && (
              <div className="flex flex-wrap gap-4">
                {form.people.members.map((m) => (
                  <label key={m.id} className="flex min-h-10 items-center gap-2">
                    <input type="checkbox" className="size-4" checked={v.subset.includes(m.id)} onChange={(e) => set({ subset: e.target.checked ? [...v.subset, m.id] : v.subset.filter((x) => x !== m.id) })} />
                    <span className="break-words">{nameOf(m.id)}</span>
                  </label>
                ))}
              </div>
            )}
          </fieldset>
        )}
        <div className="col-span-2 empty:hidden">
          <PerDayField form={form} />
        </div>
        <div className="col-span-2">{editing ? <StoredReceipts groupId={group.id} group={group} row={editing} desktop /> : <NewReceipts form={form.receipts} desktop />}</div>
      </form>
      {after}
      {deleteDialog}
    </SidePanel>
  );
}
