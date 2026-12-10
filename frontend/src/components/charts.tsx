// Plain HTML/CSS charts (ticket 027: no chart library). Lengths are display ratios of the API's
// cents; every colour is a theme name from tokens.css.
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { barWidth, compactMoney, percentOf } from "../lib/insights";
import { formatMoney } from "../lib/money";

export type TableRow = { key: string; label: string; cents: number };

export function ChartCard({ title, aside, table, children, footer }: { title: string; aside?: ReactNode; table?: TableRow[]; children: ReactNode; footer?: ReactNode }) {
  const [asTable, setAsTable] = useState(false);
  return (
    <section className="space-y-3 rounded-card border border-line bg-card p-4" aria-label={title}>
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-heading text-md font-semibold">{title}</h2>
        {aside}
      </div>
      {asTable && table ? <ChartTable title={title} rows={table} /> : children}
      {footer}
      {table && (
        <button type="button" className="min-h-11 text-xs font-medium text-primary underline-offset-2 hover:underline" onClick={() => setAsTable((v) => !v)}>
          {asTable ? "Show as chart" : "Show as table"}
        </button>
      )}
    </section>
  );
}

function ChartTable({ title, rows }: { title: string; rows: TableRow[] }) {
  return (
    <table className="w-full text-sm">
      <caption className="sr-only">{title}</caption>
      <thead>
        <tr className="text-left text-xs text-muted">
          <th scope="col" className="py-1 font-medium">
            Name
          </th>
          <th scope="col" className="py-1 text-right font-medium">
            Amount
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.key} className="border-t border-line-subtle">
            <th scope="row" className="py-2 text-left font-normal">
              {r.label}
            </th>
            <td className="py-2 text-right font-semibold tabular-nums">{formatMoney(r.cents)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export type Bar = { key: string; label: string; cents: number; tag?: string; to?: string };

/** Ranked horizontal bars, one hue; the longest is the largest value. */
export function HBars({ bars, total }: { bars: Bar[]; total: number }) {
  const max = Math.max(0, ...bars.map((b) => b.cents));
  return (
    <ul className="space-y-3">
      {bars.map((b) => {
        const body = (
          <>
            <span className="flex items-center justify-between gap-2 text-md">
              <span className="flex min-w-0 items-center gap-1.5">
                <span className="min-w-0 break-words font-medium">{b.label}</span>
                {b.tag && <span className="rounded-sm bg-highlight-soft px-1.5 text-xs font-semibold text-primary">{b.tag}</span>}
              </span>
              <span className="shrink-0 tabular-nums">
                <b>{formatMoney(b.cents)}</b> <span className="text-xs text-muted">{percentOf(b.cents, total)}</span>
              </span>
            </span>
            <span className="block h-2.5 overflow-hidden rounded-sm bg-line-subtle">
              <span className="block h-2.5 rounded-r-sm bg-primary" style={{ width: barWidth(b.cents, max) }} />
            </span>
          </>
        );
        const label = `${b.label}: ${formatMoney(b.cents)}`;
        return (
          <li key={b.key}>
            {b.to ? (
              <Link to={b.to} aria-label={label} className="flex min-h-11 flex-col justify-center gap-1.5 text-ink">
                {body}
              </Link>
            ) : (
              <div role="img" aria-label={label} className="flex flex-col gap-1.5">
                {body}
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

export type Column = { key: string; label: string; cents: number; current: boolean; name?: string };

/** Vertical columns: the current period dark, past periods light. */
export function Columns({ cols, height = 104, values = false }: { cols: Column[]; height?: number; values?: boolean }) {
  const max = Math.max(0, ...cols.map((c) => c.cents));
  return (
    <div>
      <div className="grid items-end gap-2 border-b border-line" style={{ gridTemplateColumns: `repeat(${cols.length}, minmax(0, 1fr))`, height }}>
        {cols.map((c) => (
          <div key={c.key} role="img" aria-label={`${c.name ?? c.label}: ${formatMoney(c.cents)}`} className="flex h-full flex-col items-center justify-end gap-1">
            {values && <span className="text-xs text-muted">{compactMoney(c.cents)}</span>}
            <span className={`block w-full rounded-t-sm ${c.current ? "bg-primary" : "bg-highlight"}`} style={{ height: max > 0 ? barWidth(c.cents, max) : "0%" }} />
          </div>
        ))}
      </div>
      <div className="mt-1 grid gap-2 text-center text-xs text-muted" style={{ gridTemplateColumns: `repeat(${cols.length}, minmax(0, 1fr))` }}>
        {cols.map((c) => (
          <span key={c.key}>{c.label}</span>
        ))}
      </div>
    </div>
  );
}

/** 054: a desktop range URL opened on the phone shows a month instead — said, never silent. */
export function RangeNotice({ text }: { text: string }) {
  return (
    <p role="status" className="rounded-card border border-line bg-highlight-soft px-4 py-2.5 text-sm" data-testid="range-fallback">
      {text}
    </p>
  );
}
