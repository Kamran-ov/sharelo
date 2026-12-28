import type { KeyboardEvent } from "react";

import type { CategoryNode, GroupDetail } from "../../api";
import { Button, ErrorText, segItem } from "../../components/ui";
import { otherOf, type Who } from "../../lib/presets";
import { MONTH_NAMES } from "../../lib/recurrence";
import type { RuleLike } from "../../lib/ruleBody";
import { ENDED_MARK } from "../../lib/sharing";
import { useRuleForm } from "../../pages/useRuleForm";
import CategoryCombo from "../ui/CategoryCombo";
import SidePanel from "../ui/SidePanel";

const FIELD = "h-10 w-full min-w-0 rounded-sm border border-line bg-card px-3 text-md text-ink";
const LABEL = "flex flex-col gap-1 text-sm text-muted";

/**
 * Add / edit a recurring rule on desktop (053): every field at once in the side panel, the same
 * form state and request body as the phone `RuleSheet` (`useRuleForm`). Ctrl/Cmd+Enter saves.
 */
export default function RulePanel({
  group,
  tree,
  editing,
  draft,
  warning,
  error,
  busy,
  onSubmit,
  onClose,
}: {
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
}) {
  const { v, set, ids, payerIds, two, solo, nameOf, cents, dayOk, endOk, valid, preview, body } = useRuleForm(group, tree, editing, draft);

  const save = () => {
    if (!valid || busy) return;
    onSubmit(body());
  };
  const keys = (e: KeyboardEvent) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      save();
    }
  };

  const whoOptions: [Who, string][] = two
    ? [["half", "50/50"], ["personal", "Only me"], ["all_other", `All ${nameOf(otherOf(v.payerId, ids))}`], ["custom", "Custom %"]]
    : [["equal", "Equal among everyone"], ["personal", "Only me"]];

  const footer = (
    <div className="space-y-3">
      {error && <ErrorText>{error}</ErrorText>}
      <div className="flex items-center justify-between gap-3">
        <span className="text-xs text-muted">Ctrl/⌘ + Enter to save · Esc to close</span>
        <Button type="submit" form="rule-panel-form" variant="primary" className="min-h-10" disabled={!valid || busy}>
          Save
        </Button>
      </div>
    </div>
  );

  return (
    <SidePanel title={editing ? "Edit recurring expense" : "New recurring expense"} onClose={onClose} footer={footer}>
      <form
        id="rule-panel-form"
        onKeyDown={keys}
        onSubmit={(e) => {
          e.preventDefault();
          save();
        }}
        className="grid grid-cols-2 gap-x-4 gap-y-4"
      >
        {warning && (
          <p className="col-span-2 break-words rounded-card border border-highlight bg-highlight-soft p-3 text-sm" data-testid="bank-warning">
            {warning}
          </p>
        )}
        <label className={LABEL}>
          Amount ({group.currency})
          <input
            className={`${FIELD} text-right tabular-nums`}
            inputMode="decimal"
            autoFocus
            value={v.amountText}
            onChange={(e) => set({ amountText: e.target.value })}
            aria-invalid={v.amountText !== "" && cents === null}
          />
        </label>
        <div className={LABEL}>
          Category
          <CategoryCombo tree={tree} value={v.category || null} className={FIELD} label="Category" onChange={(category) => set({ category })} />
        </div>
        <label className={`${LABEL} col-span-2`}>
          Description
          <input className={FIELD} value={v.description} onChange={(e) => set({ description: e.target.value })} />
        </label>

        {!solo && (
          <label className={`${LABEL} col-span-2`}>
            Who paid
            <select className={FIELD} value={v.payerId} onChange={(e) => set({ payerId: Number(e.target.value) })}>
              {payerIds.map((id) => (
                <option key={id} value={id}>
                  {ids.includes(id) ? nameOf(id) : `${nameOf(id)} (${ENDED_MARK})`}
                </option>
              ))}
            </select>
          </label>
        )}
        {!solo && (
          <div className="col-span-2 space-y-2">
            <span className="text-sm text-muted">Who it&apos;s for</span>
            <div className="grid auto-cols-fr grid-flow-col gap-1 rounded-md bg-sunken p-1" role="group" aria-label="Who it's for">
              {whoOptions.map(([who, label]) => (
                <button key={who} type="button" aria-pressed={v.who === who} className={`${segItem(v.who === who)} min-h-10 text-sm`} onClick={() => set({ who })}>
                  {label}
                </button>
              ))}
            </div>
            {v.who === null && <p className="text-sm text-muted">Custom split — kept as it is</p>}
            {two && v.who === "custom" && (
              <label className="block">
                <span className="text-sm text-muted">
                  {nameOf(v.payerId)} {v.percent}% · {nameOf(otherOf(v.payerId, ids))} {100 - v.percent}%
                </span>
                <input type="range" className="w-full" min={5} max={95} step={5} value={v.percent} onChange={(e) => set({ percent: Number(e.target.value) })} aria-label="Payer's percent" />
              </label>
            )}
          </div>
        )}

        <div className="col-span-2 space-y-1">
          <span className="text-sm text-muted">Frequency</span>
          <div className="grid auto-cols-fr grid-flow-col gap-1 rounded-md bg-sunken p-1" role="group" aria-label="Frequency">
            {(["monthly", "yearly"] as const).map((f) => (
              <button key={f} type="button" aria-pressed={v.frequency === f} className={`${segItem(v.frequency === f)} min-h-10 text-sm`} onClick={() => set({ frequency: f })}>
                {f === "monthly" ? "Monthly" : "Yearly"}
              </button>
            ))}
          </div>
        </div>
        {v.frequency === "yearly" ? (
          <label className={LABEL}>
            Month
            <select className={FIELD} value={v.month} onChange={(e) => set({ month: Number(e.target.value) })}>
              {MONTH_NAMES.map((name, i) => (
                <option key={name} value={i + 1}>
                  {name}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <span aria-hidden="true" />
        )}
        <label className={LABEL}>
          Day of month
          <input
            className={FIELD}
            inputMode="numeric"
            value={Number.isNaN(v.day) ? "" : v.day}
            onChange={(e) => set({ day: Number.parseInt(e.target.value, 10) })}
            aria-invalid={!dayOk}
          />
        </label>
        <label className={LABEL}>
          Start date
          <input type="date" className={FIELD} value={v.startDate} onChange={(e) => set({ startDate: e.target.value })} />
        </label>
        <label className={LABEL}>
          End date (optional)
          <input type="date" className={FIELD} value={v.endDate} onChange={(e) => set({ endDate: e.target.value })} aria-invalid={!endOk} />
        </label>
        {preview.length > 0 && (
          <p className="col-span-2 break-words rounded-card border border-line bg-card p-3 text-sm" data-testid="preview">
            Next: {preview.join(", ")}
          </p>
        )}
      </form>
    </SidePanel>
  );
}
