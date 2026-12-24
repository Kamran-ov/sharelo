// Ticket 065: the year in review's cards. They show a `ReviewModel` and nothing else, so what the
// model leaves out (hidden amounts) cannot appear in the page, the print view or a tooltip.
import type { ReactNode } from "react";

import { personFill } from "../lib/people";
import type { ReviewModel, ReviewRow, ReviewSection } from "../lib/yearReview";
import { useTip } from "./useTip";

const length = (ratio: number) => (ratio > 0 ? `${Math.max(1, Math.round(ratio * 1000) / 10)}%` : "0%");
const rowText = (r: ReviewRow) => [r.label, r.value, r.note].filter(Boolean).join(" · ");

/** One column per month. `wide` has room for every figure; the phone prints the named two. */
function ColumnsChart({ section, wide }: { section: ReviewSection; wide: boolean }) {
  const { bind, tip } = useTip();
  const grid = { gridTemplateColumns: `repeat(${section.rows.length}, minmax(0, 1fr))` };
  return (
    <div role="list" aria-label={section.title} className="grid gap-1" style={grid}>
      {section.rows.map((r, i) => (
        <div key={r.key} role="listitem" className="relative min-w-0 text-center text-xs text-muted" data-testid="review-month">
          {tip(r.key, rowText(r), `bottom-full mb-1 ${i < section.rows.length / 2 ? "left-0" : "right-0"}`)}
          <div role="img" tabIndex={0} aria-label={rowText(r)} {...bind(r.key)}>
            <div className="flex h-[128px] flex-col items-center justify-end" aria-hidden="true">
              <span className="whitespace-nowrap tabular-nums">{wide || r.mark ? r.short : ""}</span>
              <span className={`block w-full shrink-0 rounded-t-sm ${r.mark ? "bg-primary" : "bg-highlight"}`} style={{ height: `${Math.round(r.ratio * 100)}px` }} />
            </div>
            <span aria-hidden="true">{wide ? r.label.slice(0, 3) : r.label.slice(0, 1)}</span>
          </div>
        </div>
      ))}
    </div>
  );
}

function BarsChart({ section }: { section: ReviewSection }) {
  return (
    <ul className="space-y-3">
      {section.rows.map((r) => (
        <li key={r.key} data-testid="review-row">
          <span className="flex items-baseline justify-between gap-3">
            <span className="min-w-0 break-words font-medium">{r.label}</span>
            <b className="shrink-0 tabular-nums">{r.value}</b>
          </span>
          <span aria-hidden="true" className="mt-1 block h-2 overflow-hidden rounded-sm bg-line-subtle">
            <span className={`block h-2 rounded-r-sm ${r.slot ? personFill(r.slot) : "bg-primary"}`} style={{ width: length(r.ratio) }} />
          </span>
          {r.note && <span className="mt-1 block break-words text-xs text-muted">{r.note}</span>}
        </li>
      ))}
    </ul>
  );
}

export function ReviewCard({ section, wide = false, className = "" }: { section: ReviewSection; wide?: boolean; className?: string }) {
  return (
    <section aria-label={section.title} data-testid={`review-${section.key}`} className={`min-w-0 space-y-3 rounded-card border border-line bg-card p-4 ${className}`}>
      <div className="space-y-1">
        <h2 className="font-heading text-lg font-semibold">{section.title}</h2>
        {section.sentence && <p className="break-words text-sm text-muted">{section.sentence}</p>}
      </div>
      {section.kind === "columns" ? <ColumnsChart section={section} wide={wide} /> : <BarsChart section={section} />}
    </section>
  );
}

/** The year in one or two sentences, on the brand's soft ground. */
export function ReviewHeadline({ model, children }: { model: ReviewModel; children?: ReactNode }) {
  return (
    <div className="space-y-1.5 rounded-hero bg-highlight-soft p-5" data-testid="review-headline">
      {model.until && <p className="text-sm font-semibold text-primary">{model.until}</p>}
      <p className="break-words font-heading text-xl font-semibold">{model.headline}</p>
      {model.compare && <p className="break-words text-md">{model.compare}</p>}
      {children}
    </div>
  );
}
