import { useEffect, useRef, useState } from "react";

import type { CategoryNode } from "../../api";
import { Button } from "../../components/ui";
import type { Filters } from "../../lib/expenseFilters";
import CategoryCombo from "./CategoryCombo";

export const SEARCH_DEBOUNCE_MS = 300;

const FIELD = "h-9 min-w-0 rounded-sm border border-line bg-card px-2 text-sm text-ink";

/** True when any filter the bar shows is set. */
export function anyFilter(f: Filters): boolean {
  return Boolean(f.q || f.from || f.to || f.category !== undefined || f.payer !== undefined);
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
}: {
  value: Filters;
  onChange: (f: Filters) => void;
  tree: CategoryNode[];
  members: { id: number; name: string }[];
  memberLabel?: string;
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
        <CategoryCombo tree={tree} value={value.category ?? null} className={`${FIELD} w-full`} label="Category filter" onChange={(id) => set({ category: id })} />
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
