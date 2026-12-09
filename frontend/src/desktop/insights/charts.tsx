// Desktop Insights charts (054). One chart system on the 027 rules: plain HTML/CSS, lengths are
// display ratios of the API's cents, every colour a theme name from tokens.css. Every mark is a
// focusable button (or `role="img"`) whose `aria-label` carries the tooltip's text, so the
// tooltip shown on hover and on keyboard focus is never the only way to read a value.
import { useId, useState, type ReactNode } from "react";

import { barWidth, compactMoney, percentOf } from "../../lib/insights";
import { formatMoney } from "../../lib/money";

export type Mark = { key: string; label: string; name: string; cents: number; selected?: boolean; tag?: string };

export const tipText = (m: { name: string; cents: number }, total?: number) => {
  const share = total != null ? percentOf(m.cents, total) : "";
  return `${m.name} · ${formatMoney(m.cents)}${share ? ` · ${share}` : ""}`;
};

/** One tooltip per chart: the mark under the pointer or with focus. */
function useTip() {
  const id = useId();
  const [active, setActive] = useState<string | null>(null);
  const bind = (key: string) => ({
    onMouseEnter: () => setActive(key),
    onMouseLeave: () => setActive((a) => (a === key ? null : a)),
    onFocus: () => setActive(key),
    onBlur: () => setActive((a) => (a === key ? null : a)),
    "aria-describedby": active === key ? id : undefined,
  });
  const tip = (key: string, text: string, className = "") =>
    active === key ? (
      <span id={id} role="tooltip" className={`pointer-events-none absolute z-10 whitespace-nowrap rounded-md border border-line bg-card px-2 py-1 text-xs font-medium text-ink shadow-segment ${className}`}>
        {text}
      </span>
    ) : null;
  return { bind, tip };
}

/** Columns over time (months, days or years). The selected column is dark; a click selects. */
export function TimeChart({ marks, height = 220, onSelect, label }: { marks: Mark[]; height?: number; onSelect?: (m: Mark) => void; label: string }) {
  const { bind, tip } = useTip();
  const max = Math.max(0, ...marks.map((m) => m.cents));
  const cols = { gridTemplateColumns: `repeat(${marks.length}, minmax(0, 1fr))` };
  return (
    <div>
      <div className="flex items-end justify-between text-xs text-muted">
        <span aria-hidden="true">{max > 0 ? compactMoney(max) : ""}</span>
      </div>
      <div role="list" aria-label={label} className="relative grid items-end gap-1 border-b border-t border-dashed border-line-subtle border-b-line" style={{ ...cols, height }}>
        {marks.map((m, i) => {
          const text = tipText(m);
          const bar = <span className={`block w-full rounded-t-sm ${m.selected ? "bg-primary" : "bg-highlight"}`} style={{ height: max > 0 ? barWidth(m.cents, max) : "0%" }} />;
          const edge = i < marks.length / 2 ? "left-0" : "right-0";
          return (
            <div key={m.key} role="listitem" className="relative flex h-full flex-col justify-end" data-testid="time-mark" data-key={m.key}>
              {tip(m.key, text, `bottom-full mb-1 ${edge}`)}
              {onSelect ? (
                <button type="button" aria-label={text} aria-pressed={!!m.selected} className="flex h-full flex-col justify-end rounded-t-sm hover:opacity-80" onClick={() => onSelect(m)} {...bind(m.key)}>
                  {bar}
                </button>
              ) : (
                <span role="img" aria-label={text} tabIndex={0} className="flex h-full flex-col justify-end" {...bind(m.key)}>
                  {bar}
                </span>
              )}
            </div>
          );
        })}
      </div>
      <div className="mt-1 grid gap-1 text-center text-xs text-muted" style={cols} aria-hidden="true">
        {marks.map((m) => (
          <span key={m.key} className="truncate">
            {m.label}
          </span>
        ))}
      </div>
    </div>
  );
}

/** Ranked horizontal bars; each a button when `onOpen` is given. */
export function RankedBars({ marks, total, onOpen, label }: { marks: Mark[]; total: number; onOpen?: (m: Mark) => void; label: string }) {
  const { bind, tip } = useTip();
  const max = Math.max(0, ...marks.map((m) => m.cents));
  return (
    <ul aria-label={label} className="space-y-1">
      {marks.map((m) => {
        const text = tipText(m, total);
        const body = (
          <>
            <span className="flex items-center justify-between gap-2 text-sm">
              <span className="flex min-w-0 items-center gap-1.5">
                <span className="min-w-0 truncate font-medium">{m.label}</span>
                {m.tag && <span className="rounded-sm bg-highlight-soft px-1.5 text-xs font-semibold text-primary">{m.tag}</span>}
              </span>
              <span className="shrink-0 tabular-nums">
                <b>{formatMoney(m.cents)}</b> <span className="text-xs text-muted">{percentOf(m.cents, total)}</span>
              </span>
            </span>
            <span className="block h-2 overflow-hidden rounded-sm bg-line-subtle">
              <span className="block h-2 rounded-r-sm bg-primary" style={{ width: barWidth(m.cents, max) }} />
            </span>
          </>
        );
        return (
          <li key={m.key} className="relative" data-testid="ranked-bar" data-key={m.key}>
            {tip(m.key, text, "bottom-full right-0 mb-1")}
            {onOpen ? (
              <button type="button" aria-label={text} className="flex w-full flex-col gap-1 rounded-md px-2 py-1.5 text-left text-ink hover:bg-sunken" onClick={() => onOpen(m)} {...bind(m.key)}>
                {body}
              </button>
            ) : (
              <div role="img" aria-label={text} tabIndex={0} className="flex flex-col gap-1 px-2 py-1.5" {...bind(m.key)}>
                {body}
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** Fixed vs flexible: one bar in two parts; Fixed opens its expenses when `onOpenFixed` is set. */
export function SplitBar({ fixed, flexible, onOpenFixed }: { fixed: number; flexible: number; onOpenFixed?: () => void }) {
  const { bind, tip } = useTip();
  const total = fixed + flexible;
  const parts: { key: string; name: string; cents: number; fill: string }[] = [
    { key: "fixed", name: "Fixed", cents: fixed, fill: "bg-primary" },
    { key: "flexible", name: "Flexible", cents: flexible, fill: "bg-highlight" },
  ];
  return (
    <div className="space-y-2">
      <div className="relative flex h-4 gap-0.5">
        {parts.map((p) =>
          p.cents > 0 ? (
            <span key={p.key} role="img" aria-label={tipText(p, total)} tabIndex={0} className={`${p.fill} first:rounded-l-sm last:rounded-r-sm`} style={{ flexGrow: p.cents }} {...bind(p.key)}>
              {tip(p.key, tipText(p, total), "bottom-full left-0 mb-1")}
            </span>
          ) : null,
        )}
      </div>
      <div className="flex justify-between gap-2 text-sm">
        <Legend fill="bg-primary">
          Fixed{" "}
          {onOpenFixed ? (
            <button type="button" className="font-semibold tabular-nums text-primary underline-offset-2 hover:underline" onClick={onOpenFixed} aria-label={`Fixed: ${formatMoney(fixed)}, show expenses`}>
              {formatMoney(fixed)}
            </button>
          ) : (
            <b className="tabular-nums">{formatMoney(fixed)}</b>
          )}
        </Legend>
        <Legend fill="bg-highlight">
          Flexible <b className="tabular-nums">{formatMoney(flexible)}</b>
        </Legend>
      </div>
    </div>
  );
}

function Legend({ fill, children }: { fill: string; children: ReactNode }) {
  return (
    <span className="flex items-center gap-1.5">
      <span aria-hidden="true" className={`size-2.5 rounded-[3px] ${fill}`} />
      {children}
    </span>
  );
}
