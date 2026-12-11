import { useState } from "react";

import type { CategoryNode, GroupDetail } from "../api";
import Sheet from "../components/Sheet";
import { Button, Chip, ErrorText, INPUT } from "../components/ui";
import { localToday } from "../lib/dates";
import { DATE_PRESETS, presetOf, presetRange, roundedBounds, SOURCES, SPLIT_TYPE_LABELS, SPLIT_TYPES, type Filters, type SearchSummary, type Source } from "../lib/expenseFilters";
import { DEFAULT_SORT, isSort, sortOptions, type ExpenseSort } from "../lib/expenseSort";
import { centsToInput, formatMoney, parseAmountForSubmit } from "../lib/money";
import { filterTree } from "../lib/categories";

/** Edits a copy of the filters and the sort; Apply writes them (the filters to the URL, the
 *  sort to the URL and this device, 057). The search words stay in the field on the page. */
export default function FilterSheet({
  group,
  tree,
  value,
  canIncludeTrips,
  sort = DEFAULT_SORT,
  home = false,
  currency,
  bounds,
  onApply,
  onClose,
}: {
  group: GroupDetail;
  tree: CategoryNode[];
  value: Filters;
  canIncludeTrips: boolean;
  sort?: ExpenseSort;
  /** The list on screen reads Home (its currency and sort choices). */
  home?: boolean;
  /** The list's money currency (the Home currency on the Home list). */
  currency?: string;
  /** The list on screen's summary: its amount bounds are the placeholders (057). */
  bounds?: SearchSummary;
  onApply: (f: Filters, sort: ExpenseSort) => void;
  onClose: () => void;
}) {
  const today = localToday();
  const [f, setF] = useState<Filters>(value);
  const [minText, setMinText] = useState(value.min !== undefined ? centsToInput(value.min) : "");
  const [maxText, setMaxText] = useState(value.max !== undefined ? centsToInput(value.max) : "");
  const [error, setError] = useState<string | null>(null);
  const [nextSort, setNextSort] = useState<ExpenseSort>(sort);
  const range = roundedBounds(bounds?.amount_min_cents, bounds?.amount_max_cents);
  const shownHome = !!f.home && canIncludeTrips;
  const set = (patch: Partial<Filters>) => setF((old) => ({ ...old, ...patch }));
  const preset = presetOf(f, today);

  const apply = () => {
    const amount = (text: string) => (text.trim() === "" ? undefined : parseAmountForSubmit(text));
    const min = amount(minText);
    const max = amount(maxText);
    if (min === null || max === null) return setError("Amounts look like 12.50");
    if (min !== undefined && max !== undefined && min > max) return setError("The lowest amount is above the highest");
    if (f.from && f.to && f.from > f.to) return setError("The start date is after the end date");
    const next: Filters = { ...f, min, max };
    for (const k of Object.keys(next) as (keyof Filters)[]) if (next[k] === undefined || next[k] === "") delete next[k];
    onApply(next, nextSort);
  };

  return (
    <Sheet title="Filters" onClose={onClose}>
      <div className="flex flex-col gap-5">
        <label className="flex flex-col gap-1 text-sm text-muted">
          Sort by
          <select aria-label="Sort by" className={INPUT} value={nextSort} onChange={(e) => isSort(e.target.value) && setNextSort(e.target.value)}>
            {sortOptions(shownHome).map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </label>

        <fieldset className="flex flex-col gap-2">
          <legend className="pb-2 text-sm text-muted">Date</legend>
          <div className="flex flex-wrap gap-2">
            {DATE_PRESETS.map((p) => (
              <Chip key={p.value} selected={preset === p.value} onClick={() => set(presetRange(p.value, today))}>
                {p.label}
              </Chip>
            ))}
            <Chip selected={!f.from && !f.to} onClick={() => set({ from: undefined, to: undefined })}>
              Any time
            </Chip>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <label className="flex min-w-0 flex-col gap-1 text-sm text-muted">
              From
              <input type="date" aria-label="From date" className={INPUT} value={f.from ?? ""} onChange={(e) => set({ from: e.target.value || undefined })} />
            </label>
            <label className="flex min-w-0 flex-col gap-1 text-sm text-muted">
              To
              <input type="date" aria-label="To date" className={INPUT} value={f.to ?? ""} onChange={(e) => set({ to: e.target.value || undefined })} />
            </label>
          </div>
        </fieldset>

        <label className="flex flex-col gap-1 text-sm text-muted">
          Category
          <select aria-label="Category" className={INPUT} value={f.category ?? ""} onChange={(e) => set({ category: e.target.value ? Number(e.target.value) : undefined })}>
            <option value="">Any category</option>
            {filterTree(tree).map((p) => (
              <optgroup key={p.id} label={p.name}>
                <option value={p.id}>All of {p.name}</option>
                {p.children.map((k) => (
                  <option key={k.id} value={k.id}>
                    {k.name}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
        </label>

        {!f.home && !group.is_solo && (
          <label className="flex flex-col gap-1 text-sm text-muted">
            Paid by
            <select aria-label="Paid by" className={INPUT} value={f.payer ?? ""} onChange={(e) => set({ payer: e.target.value ? Number(e.target.value) : undefined })}>
              <option value="">Anyone</option>
              {group.members.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.display_name}
                </option>
              ))}
            </select>
          </label>
        )}

        <fieldset className="grid grid-cols-2 gap-2">
          <legend className="pb-2 text-sm text-muted">Amount ({(home ? currency : undefined) ?? group.currency})</legend>
          <input aria-label="Lowest amount" inputMode="decimal" placeholder={range ? `from ${formatMoney(range.min)}` : "Min"} className={INPUT} value={minText} onChange={(e) => setMinText(e.target.value)} />
          <input aria-label="Highest amount" inputMode="decimal" placeholder={range ? `up to ${formatMoney(range.max)}` : "Max"} className={INPUT} value={maxText} onChange={(e) => setMaxText(e.target.value)} />
        </fieldset>

        <fieldset>
          <legend className="pb-2 text-sm text-muted">Split type</legend>
          <div className="flex flex-wrap gap-2">
            <Chip selected={!f.splitTypes?.length} onClick={() => set({ splitTypes: undefined })}>
              Any split
            </Chip>
            {SPLIT_TYPES.map((t) => {
              const on = !!f.splitTypes?.includes(t);
              return (
                <Chip
                  key={t}
                  selected={on}
                  onClick={() => {
                    const next = SPLIT_TYPES.filter((x) => (x === t ? !on : !!f.splitTypes?.includes(x)));
                    set({ splitTypes: next.length ? next : undefined });
                  }}
                >
                  {SPLIT_TYPE_LABELS[t]}
                </Chip>
              );
            })}
          </div>
        </fieldset>

        <fieldset>
          <legend className="pb-2 text-sm text-muted">Source</legend>
          <div className="flex flex-wrap gap-2">
            <Chip selected={!f.source} onClick={() => set({ source: undefined })}>
              Any
            </Chip>
            {SOURCES.map((s) => (
              <Chip key={s.value} selected={f.source === s.value} onClick={() => set({ source: s.value as Source })}>
                {s.label}
              </Chip>
            ))}
          </div>
        </fieldset>

        {canIncludeTrips && (
          <label className="flex min-h-11 items-center justify-between gap-3 text-md">
            <span>Include linked trips</span>
            <input type="checkbox" className="size-5" checked={!!f.home} onChange={(e) => set({ home: e.target.checked || undefined, payer: undefined })} />
          </label>
        )}

        {error && <ErrorText>{error}</ErrorText>}
        <div className="flex gap-2">
          <Button className="flex-1" onClick={() => onApply({ ...(value.q ? { q: value.q } : {}) }, nextSort)}>
            Clear all
          </Button>
          <Button variant="primary" className="flex-1" onClick={apply}>
            Show results
          </Button>
        </div>
      </div>
    </Sheet>
  );
}
