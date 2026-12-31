import { useMemo, useState } from "react";

import type { CategoryNode, GroupDetail } from "../api";
import CategoryPicker from "../components/CategoryPicker";
import Sheet from "../components/Sheet";
import { INPUT, SEG_TRACK, segItem } from "../components/ui";
import { otherOf, type Who } from "../lib/presets";
import { MONTH_NAMES } from "../lib/recurrence";
import type { RuleLike } from "../lib/ruleBody";
import { ENDED_MARK } from "../lib/sharing";
import { useRuleForm } from "./useRuleForm";

const input = INPUT;
const seg = segItem;

export { initialRuleValues } from "./useRuleForm";

interface Props {
  group: GroupDetail;
  tree: CategoryNode[];
  editing?: RuleLike;
  /** 066: a new rule filled in from a found payment. */
  draft?: RuleLike;
  warning?: string;
  error?: string | null;
  busy?: boolean;
  onSubmit: (body: Record<string, unknown>) => void;
  onClose: () => void;
}

export default function RuleSheet({ group, tree, editing, draft, warning, error, busy, onSubmit, onClose }: Props) {
  const { v, set, ids, payerIds, two, solo, nameOf, categoryName, cents, dayOk, endOk, valid, preview, body } = useRuleForm(group, tree, editing, draft);
  const [picking, setPicking] = useState(false);
  const counts = useMemo(() => new Map<number, number>(), []);

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!valid || busy) return;
    onSubmit(body());
  };

  return (
    <Sheet title={editing ? "Edit recurring expense" : "New recurring expense"} onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        {warning && (
          <p className="break-words rounded-card border border-highlight bg-highlight-soft p-3 text-sm" data-testid="bank-warning">
            {warning}
          </p>
        )}
        <label className="block">
          <span className="text-sm text-muted">Amount ({group.currency})</span>
          <input
            className={`${input} h-14 font-heading text-xl font-semibold`}
            inputMode="decimal"
            autoFocus
            value={v.amountText}
            onChange={(e) => set({ amountText: e.target.value })}
            aria-invalid={v.amountText !== "" && cents === null}
          />
        </label>
        <label className="block">
          <span className="text-sm text-muted">Description</span>
          <input className={input} value={v.description} onChange={(e) => set({ description: e.target.value })} />
        </label>
        <div>
          <span className="text-sm text-muted">Category</span>
          <button type="button" className={`${input} text-left`} onClick={() => setPicking((p) => !p)} aria-expanded={picking}>
            {categoryName ? `${categoryName.parent} › ${categoryName.name}` : "Choose…"}
          </button>
          {picking && (
            <CategoryPicker
              tree={tree}
              counts={counts}
              current={v.category}
              onPick={(category) => {
                set({ category });
                setPicking(false);
              }}
            />
          )}
        </div>

        {!solo && (
        <>
        <div>
          <span className="text-sm text-muted">Who paid</span>
          {two && payerIds.length === 2 ? (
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
                  {ids.includes(id) ? nameOf(id) : `${nameOf(id)} (${ENDED_MARK})`}
                </option>
              ))}
            </select>
          )}
        </div>

        <div>
          <span className="text-sm text-muted">Who it&apos;s for</span>
          <div className={SEG_TRACK} role="group" aria-label="Who it's for">
            {(two
              ? ([["half", "50/50"], ["personal", "Only me"], ["all_other", `All ${nameOf(otherOf(v.payerId, ids))}`], ["custom", "Custom %"]] as [Who, string][])
              : ([["equal", "Equal among everyone"], ["personal", "Only me"]] as [Who, string][])
            ).map(([who, label]) => (
              <button key={who} type="button" aria-pressed={v.who === who} className={seg(v.who === who)} onClick={() => set({ who })}>
                {label}
              </button>
            ))}
          </div>
          {v.who === null && <p className="mt-1 text-sm text-muted">Custom split — kept as it is</p>}
          {two && v.who === "custom" && (
            <label className="mt-2 block">
              <span className="text-sm text-muted">
                {nameOf(v.payerId)} {v.percent}% · {nameOf(otherOf(v.payerId, ids))} {100 - v.percent}%
              </span>
              <input type="range" className="w-full" min={5} max={95} step={5} value={v.percent} onChange={(e) => set({ percent: Number(e.target.value) })} aria-label="Payer's percent" />
            </label>
          )}
        </div>
        </>
        )}

        <div>
          <span className="text-sm text-muted">Frequency</span>
          <div className={SEG_TRACK} role="group" aria-label="Frequency">
            {(["monthly", "yearly"] as const).map((f) => (
              <button key={f} type="button" aria-pressed={v.frequency === f} className={seg(v.frequency === f)} onClick={() => set({ frequency: f })}>
                {f === "monthly" ? "Monthly" : "Yearly"}
              </button>
            ))}
          </div>
        </div>
        <div className="flex gap-2">
          {v.frequency === "yearly" && (
            <label className="block flex-1">
              <span className="text-sm text-muted">Month</span>
              <select className={input} value={v.month} onChange={(e) => set({ month: Number(e.target.value) })}>
                {MONTH_NAMES.map((name, i) => (
                  <option key={name} value={i + 1}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label className="block flex-1">
            <span className="text-sm text-muted">Day of month</span>
            <input
              className={input}
              inputMode="numeric"
              value={Number.isNaN(v.day) ? "" : v.day}
              onChange={(e) => set({ day: Number.parseInt(e.target.value, 10) })}
              aria-invalid={!dayOk}
            />
          </label>
        </div>
        <label className="block">
          <span className="text-sm text-muted">Start date</span>
          <input type="date" className={input} value={v.startDate} onChange={(e) => set({ startDate: e.target.value })} />
        </label>
        <label className="block">
          <span className="text-sm text-muted">End date (optional)</span>
          <input type="date" className={input} value={v.endDate} onChange={(e) => set({ endDate: e.target.value })} aria-invalid={!endOk} />
        </label>
        {preview.length > 0 && (
          <p className="break-words rounded-card border border-line bg-card p-3 text-sm" data-testid="preview">
            Next: {preview.join(", ")}
          </p>
        )}

        {error && (
          <p role="alert" className="break-words text-sm text-danger">
            {error}
          </p>
        )}
        <button type="submit" disabled={!valid || busy} className="min-h-14 w-full rounded-md bg-primary px-5 font-semibold text-on-primary hover:bg-primary-hover disabled:opacity-50">
          Save
        </button>
      </form>
    </Sheet>
  );
}
