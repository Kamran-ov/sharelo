// The phone Insights period controls, shared by the group, Home and Compare people pages (063).
import { currentPeriod, isCurrentOrLater, periodLabel, shiftPeriod, type Period } from "../lib/insights";
import Icon from "./Icon";
import { SEG_TRACK, segItem } from "./ui";

export function PeriodKindSwitch({ period, today, onChange }: { period: Period; today: string; onChange: (p: Period) => void }) {
  return (
    <div role="group" aria-label="Period" className={`${SEG_TRACK} w-[140px] shrink-0`}>
      {(["month", "year"] as const).map((k) => (
        <button key={k} type="button" aria-pressed={period.kind === k} className={segItem(period.kind === k)} onClick={() => onChange(currentPeriod(k, today))}>
          {k === "month" ? "Month" : "Year"}
        </button>
      ))}
    </div>
  );
}

export function PeriodStepper({ period, today, onChange }: { period: Period; today: string; onChange: (p: Period) => void }) {
  const unit = period.kind === "month" ? "month" : "year";
  return (
    <div className="flex items-center justify-between">
      <button type="button" aria-label={`Previous ${unit}`} className="flex size-11 items-center justify-center" onClick={() => onChange(shiftPeriod(period, -1))}>
        <Icon name="chevronLeft" size={20} />
      </button>
      <span className="text-md font-semibold" data-testid="period">
        {periodLabel(period)}
      </span>
      <button type="button" aria-label={`Next ${unit}`} className="flex size-11 items-center justify-center disabled:text-muted disabled:opacity-50" disabled={isCurrentOrLater(period, today)} onClick={() => onChange(shiftPeriod(period, 1))}>
        <Icon name="chevronRight" size={20} />
      </button>
    </div>
  );
}
