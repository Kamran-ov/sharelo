import { useState, type ReactNode } from "react";

import type { CategoryDefaults, CategoryNode, ExpenseRow, GroupDetail } from "../api";
import CategoryPicker from "../components/CategoryPicker";
import PerDayField from "../components/PerDayField";
import { LastTimeNote, QuickLineField, WhoHowPicker } from "../components/QuickAdd";
import { NewReceipts, StoredReceipts, type FormFile } from "../components/Receipts";
import Sheet from "../components/Sheet";
import { useNeedsInternet } from "../components/Offline";
import { shortDay } from "../lib/dates";
import { Button, ErrorText, INPUT, LoadFailure, SEG_TRACK, SEG_TRACK_WRAP, segItem } from "../components/ui";
import { exactSum, type FormValues } from "../lib/expenseBody";
import { formatMoney } from "../lib/money";
import { otherOf, type Who } from "../lib/presets";
import { useExpenseForm, type OnSubmit } from "./expenseForm";

const input = INPUT;
const seg = segItem;

interface Props {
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
  /** The "Saved" notice with Undo, inside the form so that it never covers Save. */
  notice?: ReactNode;
  onClose: () => void;
  /** 073: an expense that waits on this device. All fields as for a new one, plus Delete. */
  waiting?: boolean;
  before?: ReactNode;
}

export type { SheetSubmit } from "./expenseForm";

export default function ExpenseSheet({ group, tree, defaults, editing, draft, draftFiles, copyOf, error: failure, busy: working, onSubmit, onDelete, onAddAgain, notice, onClose, waiting = false, before }: Props) {
  // 073: only a new expense can wait; changing a stored one needs the server.
  const needsInternet = useNeedsInternet();
  const blocked = editing ? needsInternet : null;
  const error = failure ?? blocked;
  const busy = working || blocked !== null;
  const form = useExpenseForm({ group, tree, defaults, editing, draft, draftFiles, copyOf, onSubmit });
  const { v, set, ids, payerIds, payerName, two, solo, nameOf, otherName, counts, codes, categoryName, foreign, cents, lookup, rateQuery, noRate, later, preview, valid, multiPayer } = form;
  const [picking, setPicking] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const pickCategory = (category: number) => {
    form.pickCategory(category);
    setPicking(false);
  };

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!busy) void form.submit();
  };

  if (multiPayer && editing) {
    return (
      <Sheet title="Edit expense" onClose={onClose}>
        {notice}
        <p className="mb-4">{editing.description}</p>
        <p role="note" className="mb-4 rounded-md bg-sunken p-3 text-sm">
          multiple payers — edit not supported yet
        </p>
        <div className="mb-6">
          <StoredReceipts groupId={group.id} group={group} row={editing} />
        </div>
        <DeleteBlock confirm={confirmDelete} setConfirm={setConfirmDelete} onDelete={onDelete} disabled={blocked !== null} />
      </Sheet>
    );
  }

  return (
    <Sheet title={waiting ? "Waiting expense" : editing ? "Edit expense" : "New expense"} onClose={onClose}>
      {notice}
      {before}
      <form onSubmit={submit} className="space-y-4">
        {!editing && !waiting && <QuickLineField form={form} className={input} />}
        <WhoHowPicker group={form.people} v={v} set={set} />
        <LastTimeNote form={form} />
        <label className="flex flex-col items-center gap-1 py-2">
          <span className="text-sm text-muted">Amount ({v.currency})</span>
          <input
            className="w-full min-w-0 border-none bg-transparent p-0 text-center font-heading text-amount font-semibold leading-none tracking-[-1.5px] text-ink"
            inputMode="decimal"
            value={v.amountText}
            onChange={(e) => set({ amountText: e.target.value })}
            aria-invalid={v.amountText !== "" && cents === null}
          />
        </label>
        {foreign && cents !== null && (
          <p className="text-sm text-muted" data-testid="converted">
            {later ? `Converted when it is sent, at the rate of ${shortDay(v.date)}.` : preview !== null ? `≈ ${formatMoney(preview)} ${group.currency}` : lookup && rateQuery.isPending ? "Looking up the rate…" : ""}
          </p>
        )}
        {foreign && rateQuery.isError && !noRate && !later && !editing && <LoadFailure label="the exchange rate" error={rateQuery.error} retrying={rateQuery.isFetching} onRetry={() => void rateQuery.refetch()} />}
        {foreign && noRate && !editing && (
          <label className="block">
            <p role="alert" className="break-words text-sm text-danger">
              No rate for {v.currency} on {v.date}. Enter one ({group.currency} per 1 {v.currency}).
            </p>
            <input className={input} inputMode="decimal" aria-label="Manual rate" value={v.manualRate} onChange={(e) => set({ manualRate: e.target.value })} />
          </label>
        )}

        <label className="block">
          <span className="text-sm text-muted">Description</span>
          <input className={input} value={v.description} onChange={(e) => set({ description: e.target.value })} />
        </label>
        <div>
          <span className="text-sm text-muted">Category</span>
          <button type="button" className={`${input} mt-1.5 flex items-center gap-2 text-left`} onClick={() => setPicking((p) => !p)} aria-expanded={picking}>
            {categoryName ? `${categoryName.parent} › ${categoryName.name}` : "Choose…"}
          </button>
          {picking && <CategoryPicker tree={tree} counts={counts} current={v.category} onPick={pickCategory} />}
        </div>

        <label className="block">
          <span className="text-sm text-muted">Date</span>
          <input type="date" className={input} value={v.date} onChange={(e) => set({ date: e.target.value })} />
        </label>

        {editing ? <StoredReceipts groupId={group.id} group={group} row={editing} /> : <NewReceipts form={form.receipts} />}

        <details open={v.mode !== "none"} className="rounded-card border border-line bg-card px-4 py-1">
          <summary className="min-h-11 cursor-pointer font-medium leading-[2.75rem]">More</summary>
          <div className="space-y-3 pb-3">
            <PerDayField form={form} />
            {!solo && (
            <div>
              <span className="text-sm text-muted">Who paid</span>
              {two && form.ended.length === 0 ? (
                <div className={SEG_TRACK} role="group" aria-label="Who paid">
                  {ids.map((id) => (
                    <button key={id} type="button" aria-pressed={v.payerId === id} className={seg(v.payerId === id)} onClick={() => set({ payerId: id })}>
                      {nameOf(id)}
                    </button>
                  ))}
                </div>
              ) : (
                <select className={input} value={v.payerId} onChange={(e) => set({ payerId: Number(e.target.value) })} aria-label="Who paid">
                  {payerIds.map((id) => (
                    <option key={id} value={id}>
                      {payerName(id)}
                    </option>
                  ))}
                </select>
              )}
            </div>
            )}

            {!solo && (
            <div>
              <span className="text-sm text-muted">Who it&apos;s for</span>
              <div className={SEG_TRACK} role="group" aria-label="Who it's for">
                {(two
                  ? ([["half", "50/50"], ["personal", "Payer only"], ["all_other", `All ${otherName}`], ["custom", "Custom %"]] as [Who, string][])
                  : ([["equal", "Equal among everyone"], ["personal", "Payer only"]] as [Who, string][])
                ).map(([who, label]) => (
                  <button key={who} type="button" aria-pressed={v.who === who && v.mode === "none"} className={seg(v.who === who && v.mode === "none")} onClick={() => set({ who, mode: "none" })}>
                    {label}
                  </button>
                ))}
              </div>
              {v.who === null && v.mode === "exact" && <p className="mt-1 text-sm text-muted">Custom split — edit it below</p>}
              {two && v.who === "custom" && v.mode === "none" && (
                <label className="mt-2 block">
                  <span className="text-sm text-muted">
                    {nameOf(v.payerId)} {v.percent}% · {nameOf(otherOf(v.payerId, ids))} {100 - v.percent}%
                  </span>
                  <input type="range" className="w-full" min={0} max={100} step={5} value={v.percent} onChange={(e) => set({ percent: Number(e.target.value) })} aria-label="Payer's percent" />
                </label>
              )}
            </div>
            )}
            <label className="block">
              <span className="text-sm text-muted">Currency</span>
              <select className={input} value={v.currency} disabled={!!editing} onChange={(e) => set({ currency: e.target.value, mode: v.mode === "exact" ? "none" : v.mode })}>
                {codes.map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
            </label>
            {!solo && (
            <div className={SEG_TRACK_WRAP} role="group" aria-label="Split mode">
              {([["none", "Preset"], ["exact", "Exact amounts"], ["shares", "Shares"], ["subset", "Equal among some"]] as const).map(([mode, label]) => (
                <button key={mode} type="button" disabled={mode === "exact" && foreign} aria-pressed={v.mode === mode} className={seg(v.mode === mode)} onClick={() => set({ mode })}>
                  {label}
                </button>
              ))}
            </div>
            )}
            {v.mode === "exact" &&
              [...form.people.members, ...form.ended].map((m) => (
                <label key={m.id} className="flex items-center gap-2">
                  <span className="w-24 break-words text-sm">{payerName(m.id)}</span>
                  <input className={input} inputMode="decimal" aria-label={`Exact ${m.display_name}`} value={v.exactTexts[m.id] ?? ""} onChange={(e) => set({ exactTexts: { ...v.exactTexts, [m.id]: e.target.value } })} />
                </label>
              ))}
            {v.mode === "exact" && (
              <p className="text-sm text-muted">{cents === null ? "" : `Remaining ${formatMoney(cents - exactSum(v, form.people))}`}</p>
            )}
            {v.mode === "shares" &&
              [...form.people.members, ...form.ended].map((m) => (
                <label key={m.id} className="flex items-center gap-2">
                  <span className="w-24 break-words text-sm">{payerName(m.id)}</span>
                  <input className={input} inputMode="numeric" aria-label={`Shares ${m.display_name}`} value={v.sharesTexts[m.id] ?? ""} onChange={(e) => set({ sharesTexts: { ...v.sharesTexts, [m.id]: e.target.value } })} />
                </label>
              ))}
            {v.mode === "subset" &&
              form.people.members.map((m) => (
                <label key={m.id} className="flex min-h-11 items-center gap-3">
                  <input type="checkbox" className="size-5" checked={v.subset.includes(m.id)} onChange={(e) => set({ subset: e.target.checked ? [...v.subset, m.id] : v.subset.filter((x) => x !== m.id) })} />
                  <span className="break-words">{nameOf(m.id)}</span>
                </label>
              ))}
          </div>
        </details>

        <div className="sticky -bottom-7 z-10 -mx-5 space-y-2 border-t border-line bg-ground px-5 py-3">
          {error && <ErrorText>{error}</ErrorText>}
          <div className="flex gap-2">
            {!editing && !waiting && (
              <Button className="min-w-0 flex-1 text-sm" disabled={!valid || busy} onClick={() => void form.submit(true)}>
                Save and add another
              </Button>
            )}
            <Button type="submit" variant="primary" disabled={!valid || busy} className="min-w-0 flex-1">
              Save
            </Button>
          </div>
        </div>
        {editing && onAddAgain && (
          <Button className="w-full" onClick={onAddAgain}>
            Add again
          </Button>
        )}
        {(editing || waiting) && <DeleteBlock confirm={confirmDelete} setConfirm={setConfirmDelete} onDelete={onDelete} disabled={blocked !== null} />}
      </form>
    </Sheet>
  );
}

function DeleteBlock({ confirm, setConfirm, onDelete, disabled }: { confirm: boolean; setConfirm: (b: boolean) => void; onDelete?: () => void; disabled?: boolean }) {
  if (!confirm) {
    return (
      <Button variant="danger" className="w-full" disabled={disabled} onClick={() => setConfirm(true)}>
        Delete
      </Button>
    );
  }
  return (
    <div role="alertdialog" aria-label="Confirm delete" className="space-y-2 rounded-card border border-danger bg-danger-soft p-3">
      <p>Delete this expense?</p>
      <div className="flex gap-2">
        <Button className="flex-1" onClick={() => setConfirm(false)}>
          Keep
        </Button>
        <button type="button" className="min-h-11 flex-1 rounded-md bg-danger font-medium text-on-primary disabled:opacity-50" disabled={disabled} onClick={onDelete}>
          Delete for good
        </button>
      </div>
    </div>
  );
}
