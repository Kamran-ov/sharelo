// Compare people on the phone (063). Data and links: `usePeopleReport.ts`; cards shared with the
// desktop: `components/comparePeople.tsx`.
import type { GroupDetail } from "../api";
import { RangeNotice } from "../components/charts";
import { Differences, KindSwitch, PairPicker, PeopleCategories, PeopleOverTime, PersonCards } from "../components/comparePeople";
import { PeriodKindSwitch, PeriodStepper } from "../components/PhonePeriod";
import ExportButton from "../components/ExportButton";
import { QueryState } from "../components/ui";
import { periodLabel, rangeNoticeText } from "../lib/insights";
import { KIND_LABELS } from "../lib/people";
import { usePeriod, type InsightsState } from "./useInsightsData";
import { usePeopleCompare } from "./usePeopleReport";

const PHONE_MONTHS = 6;

export default function InsightsCompare({ group, state, last }: { group: GroupDetail; state: InsightsState; last?: string | null }) {
  const home = state.scope === "home";
  const [period, setPeriod, today, rangeNotice] = usePeriod(home ? undefined : last);
  const compare = usePeopleCompare(group, state, period, PHONE_MONTHS);
  const { report, inside, time, kind, category } = compare;
  const what = kind === "all" ? "Nothing spent" : `${KIND_LABELS[kind]}: nothing spent`;
  return (
    <section className="space-y-3.5 px-5 pb-6" aria-label="Compare people">
      <div className="flex items-center justify-between gap-3">
        <div className="flex min-w-0 flex-col">
          <h2 className="break-words font-heading text-xl font-semibold" data-testid="insights-title">
            {home ? "Home" : group.name}
          </h2>
          <span className="text-xs text-muted">
            {home ? "Trips in their categories" : "This group"} · {report.data?.currency ?? group.currency}
          </span>
        </div>
        <PeriodKindSwitch period={period} today={today} onChange={setPeriod} />
      </div>
      <PeriodStepper period={period} today={today} onChange={setPeriod} />
      {rangeNotice && <RangeNotice text={rangeNoticeText(period)} />}
      <KindSwitch value={kind} onChange={compare.setKind} />
      <QueryState query={report} label="the comparison">
        {(d) => (
          <>
            <PersonCards report={d} compare={compare} className={d.people.length === 2 ? "grid-cols-2" : "grid-cols-1"} />
            <QueryState query={time} label="spending over time">
              {(t) => <PeopleOverTime report={t} compare={compare} />}
            </QueryState>
            {report.isSuccess && d.total_cents === 0 ? (
              <p className="rounded-card border border-line bg-card p-4 text-md" data-testid="compare-empty">
                {what} in {periodLabel(period)}.
              </p>
            ) : (
              <>
                <PairPicker people={state.people} pair={d.pair ?? null} onChange={compare.setPair} />
                {category ? (
                  <QueryState query={inside} label="this category">
                    {(c) => (
                      <PeopleCategories
                        report={c}
                        compare={compare}
                        title={d.categories.find((r) => r.key === category)?.label ?? "Category"}
                        aside={
                          <button type="button" className="min-h-11 text-sm font-semibold text-primary" onClick={() => compare.openCategory(null)}>
                            All categories
                          </button>
                        }
                      />
                    )}
                  </QueryState>
                ) : (
                  <PeopleCategories report={d} compare={compare} title="By category" onOpen={compare.openCategory} />
                )}
                <Differences report={d} compare={compare} />
              </>
            )}
            <ExportButton label="Export table" source={compare.source} what={`People, categories and over time, ${periodLabel(period)}`} />
          </>
        )}
      </QueryState>
    </section>
  );
}
