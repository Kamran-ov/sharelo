import { useEffect, useState } from "react";

import { roundedBounds } from "../../lib/expenseFilters";
import { centsToInput, formatMoney, parseAmountForSubmit } from "../../lib/money";

const FIELD = "h-9 w-24 min-w-0 rounded-sm border border-line bg-card px-2 text-right text-sm tabular-nums text-ink";
const STEP = 100; // one whole unit of the currency

/**
 * 057: the amount range on the desktop filter bar. Min / Max money inputs (empty = no limit)
 * and a two-thumb slider over the list's own bounds (`summary.amount_min_cents/max`, the rows
 * matching every other filter, in the list's currency). Values travel as integer cents.
 *
 * Edges: no bounds (no row) → no slider; equal bounds → the slider is shown disabled; the inputs
 * always work. The slider writes on release, the inputs on Enter or leaving the field.
 */
export default function AmountRange({
  min,
  max,
  boundMin,
  boundMax,
  currency,
  onChange,
}: {
  min?: number;
  max?: number;
  boundMin?: number | null;
  boundMax?: number | null;
  currency: string;
  onChange: (range: { min?: number; max?: number }) => void;
}) {
  const bounds = roundedBounds(boundMin, boundMax);
  const [minText, setMinText] = useState(min !== undefined ? centsToInput(min) : ""); // money-input: the Min field
  const [maxText, setMaxText] = useState(max !== undefined ? centsToInput(max) : ""); // money-input: the Max field
  const [drag, setDrag] = useState<{ lo: number; hi: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setMinText(min !== undefined ? centsToInput(min) : ""), [min]); // money-input: the Min field
  useEffect(() => setMaxText(max !== undefined ? centsToInput(max) : ""), [max]); // money-input: the Max field

  const send = (lo: number | undefined, hi: number | undefined) => {
    if (lo !== undefined && hi !== undefined && lo > hi) return setError("The lowest amount is above the highest");
    setError(null);
    if (lo !== min || hi !== max) onChange({ min: lo, max: hi });
  };
  const typed = (text: string): number | undefined | null => (text.trim() === "" ? undefined : parseAmountForSubmit(text));
  const commitInputs = () => {
    const lo = typed(minText);
    const hi = typed(maxText);
    if (lo === null || hi === null) return setError("Amounts look like 12.50");
    send(lo, hi);
  };

  const lo = drag?.lo ?? (bounds ? Math.max(bounds.min, Math.min(min ?? bounds.min, bounds.max)) : 0);
  const hi = drag?.hi ?? (bounds ? Math.min(bounds.max, Math.max(max ?? bounds.max, bounds.min)) : 0);
  const release = () => {
    if (!drag || !bounds) return;
    setDrag(null);
    // A thumb at its end means "no limit" on that side.
    send(drag.lo <= bounds.min ? undefined : drag.lo, drag.hi >= bounds.max ? undefined : drag.hi);
  };
  const equal = bounds !== null && bounds.min === bounds.max;

  return (
    <fieldset className="flex flex-col gap-1 text-xs text-muted" aria-label={`Amount (${currency})`}>
      <legend className="pb-1">Amount ({currency})</legend>
      <div className="flex items-center gap-2">
        <input
          aria-label="Lowest amount"
          inputMode="decimal"
          className={FIELD}
          placeholder={bounds ? formatMoney(bounds.min) : "Min"}
          value={minText}
          onChange={(e) => setMinText(e.target.value)}
          onBlur={commitInputs}
          onKeyDown={(e) => e.key === "Enter" && commitInputs()}
        />
        {bounds && (
          <span className="relative flex h-9 w-40 items-center" data-testid="amount-slider" aria-disabled={equal}>
            <input
              type="range"
              aria-label="Lowest amount slider"
              className="pointer-events-auto absolute inset-x-0 w-full"
              min={bounds.min}
              max={bounds.max}
              step={STEP}
              value={lo}
              disabled={equal}
              onChange={(e) => setDrag({ lo: Math.min(Number(e.target.value), hi), hi })}
              onPointerUp={release}
              onKeyUp={release}
              onBlur={release}
            />
            <input
              type="range"
              aria-label="Highest amount slider"
              className="pointer-events-auto absolute inset-x-0 w-full"
              min={bounds.min}
              max={bounds.max}
              step={STEP}
              value={hi}
              disabled={equal}
              onChange={(e) => setDrag({ lo, hi: Math.max(Number(e.target.value), lo) })}
              onPointerUp={release}
              onKeyUp={release}
              onBlur={release}
            />
          </span>
        )}
        <input
          aria-label="Highest amount"
          inputMode="decimal"
          className={FIELD}
          placeholder={bounds ? formatMoney(bounds.max) : "Max"}
          value={maxText}
          onChange={(e) => setMaxText(e.target.value)}
          onBlur={commitInputs}
          onKeyDown={(e) => e.key === "Enter" && commitInputs()}
        />
      </div>
      {error && (
        <p role="alert" className="text-xs text-danger">
          {error}
        </p>
      )}
    </fieldset>
  );
}
