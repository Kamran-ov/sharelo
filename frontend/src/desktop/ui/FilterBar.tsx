import { useEffect, useRef, useState } from "react";

import type { CategoryNode } from "../../api";
import { Button } from "../../components/ui";
import { SPLIT_TYPE_LABELS, SPLIT_TYPES, type Filters, type SplitType } from "../../lib/expenseFilters";
import AmountRange from "./AmountRange";
import CategoryCombo from "./CategoryCombo";

export const SEARCH_DEBOUNCE_MS = 300;

const FIELD = "h-9 min-w-0 rounded-sm border border-line bg-card px-2 text-sm text-ink";

/** True when any filter the bar shows is set. */
export function anyFilter(f: Filters): boolean {
  return Boolean(f.q || f.from || f.to || f.category !== undefined || f.payer !== undefined || f.min !== undefined || f.max !== undefined || f.splitTypes?.length);
}

/** 057: the split-type multi-select (any of the ticked types; none ticked = any). */
function SplitSelect({ value, onChange }: { value: SplitType[]; onChange: (v: SplitType[] | undefined) => void }) {
  const summary = value.length === 0 ? "Any" : value.map((t) => SPLIT_TYPE_LABELS[t]).join(", ");
  return (
    <div className="flex flex-col gap-1 text-xs text-muted">
      <span aria-hidden="true">Split</span>
      <details className="relative">
        <summary aria-label={`Split filter: ${summary}`} className={`${FIELD} flex max-w-48 cursor-pointer list-none items-center truncate`}>
          {summary}
        </summary>
        <fieldset className="absolute z-10 mt-1 flex w-48 flex-col gap-1 rounded-sm border border-line bg-card p-2 text-sm text-ink shadow-segment">
          <legend className="sr-only">Split types</legend>
          {SPLIT_TYPES.map((t) => (
            <label key={t} className="flex min-h-8 items-center gap-2">
              <input
                type="checkbox"
                className="size-4"
                checked={value.includes(t)}
                onChange={(e) => {
                  const next = SPLIT_TYPES.filter((x) => (x === t ? e.target.checked : value.includes(x)));
                  onChange(next.length ? next : undefined);
                }}
              />
              {SPLIT_TYPE_LABELS[t]}
            </label>
          ))}
        </fieldset>
      </details>
    </div>
  );
}

/**
 * One row above a table (052): date range, category, member, search text, Clear all. Controlled
 * by the 032 `Filters` (the URL is the only state on the pages that use it); only the typed text
 * is held here until the debounce sends it.
 */
export default function FilterBar({
  value,
  onChange,
  tree,
  members,
  memberLabel = "Paid by",
  amount,
}: {
  value: Filters;
  onChange: (f: Filters) => void;
  tree: CategoryNode[];
  members: { id: number; name: string }[];
  memberLabel?: string;
  /** 057 (expenses only): the amount range and split filters, with the list's bounds/currency. */
  amount?: { currency: string; boundMin?: number | null; boundMax?: number | null };
}) {
  const [text, setText] = useState(value.q ?? "");
  const latest = useRef(value);
  latest.current = value;
  const urlQ = value.q ?? "";
  useEffect(() => setText(urlQ), [urlQ]);
  useEffect(() => {
    if (text.trim() === urlQ) return;
    const t = setTimeout(() => onChange({ ...latest.current, q: text.trim() || undefined }), SEARCH_DEBOUNCE_MS);
    return () => clearTimeout(t);
  }, [text, urlQ, onChange]);
  const set = (patch: Partial<Filters>) => onChange({ ...value, ...patch });
  return (
    <div role="search" aria-label="Filters" className="flex flex-wrap items-end gap-3">
      <label className="flex flex-col gap-1 text-xs text-muted">
        From
        <input type="date" className={FIELD} value={value.from ?? ""} onChange={(e) => set({ from: e.target.value || undefined })} />
      </label>
      <label className="flex flex-col gap-1 text-xs text-muted">
        To
        <input type="date" className={FIELD} value={value.to ?? ""} onChange={(e) => set({ to: e.target.value || undefined })} />
      </label>
      <div className="flex w-56 flex-col gap-1 text-xs text-muted">
        <span aria-hidden="true">Category</span>
        <CategoryCombo filter tree={tree} value={value.category ?? null} className={`${FIELD} w-full`} label="Category filter" onChange={(id) => set({ category: id })} />
      </div>
      <label className="flex flex-col gap-1 text-xs text-muted">
        {memberLabel}
        <select className={FIELD} value={value.payer ?? ""} onChange={(e) => set({ payer: e.target.value ? Number(e.target.value) : undefined })}>
          <option value="">Anyone</option>
          {members.map((m) => (
            <option key={m.id} value={m.id}>
              {m.name}
            </option>
          ))}
        </select>
      </label>
      {amount && (
        <>
          <AmountRange min={value.min} max={value.max} boundMin={amount.boundMin} boundMax={amount.boundMax} currency={amount.currency} onChange={(r) => set(r)} />
          <SplitSelect value={value.splitTypes ?? []} onChange={(splitTypes) => set({ splitTypes })} />
        </>
      )}
      <label className="flex min-w-48 flex-1 flex-col gap-1 text-xs text-muted">
        Search
        <input type="search" className={FIELD} value={text} placeholder="Description or shop" onChange={(e) => setText(e.target.value)} />
      </label>
      {anyFilter(value) && (
        <Button variant="ghost" className="min-h-9 text-sm" onClick={() => onChange({ home: value.home })}>
          Clear all
        </Button>
      )}
    </div>
  );
}
