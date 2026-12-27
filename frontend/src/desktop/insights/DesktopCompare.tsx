// Compare people on the desktop (063): the phone's data, links and cards in the dashboard grid.
import type { GroupDetail } from "../../api";
import { Differences, KindSwitch, PairPicker, PeopleCategories, PeopleOverTime, PersonCards } from "../../components/comparePeople";
import ExportButton from "../../components/ExportButton";
import { QueryState } from "../../components/ui";
import { anyLabel, type AnyPeriod } from "../../lib/insights";
import { KIND_LABELS } from "../../lib/people";
import type { InsightsState } from "../../pages/useInsightsData";
import { usePeopleCompare } from "../../pages/usePeopleReport";

const DESKTOP_MONTHS = 12;

export default function DesktopCompare({ group, state, period }: { group: GroupDetail; state: InsightsState; period: AnyPeriod }) {
  const compare = usePeopleCompare(group, state, period, DESKTOP_MONTHS);
  const { report, inside, time, kind, category } = compare;
  return (
    <div className="space-y-4" data-testid="desktop-compare">
      <div className="flex flex-wrap items-center gap-4">
        <div className="w-[420px]">
          <KindSwitch value={kind} onChange={compare.setKind} />
        </div>
        <div className="w-[420px]">
          <PairPicker people={state.people} pair={report.data?.pair ?? null} onChange={compare.setPair} />
        </div>
        <div className="ml-auto">
          <ExportButton label="Export table" source={compare.source} what={`People, categories and over time, ${anyLabel(period)}`} disabled={!report.data} />
        </div>
      </div>
      <QueryState query={report} label="the comparison">
        {(d) => (
          <>
            <PersonCards report={d} compare={compare} className="grid-cols-[repeat(auto-fit,minmax(14rem,1fr))]" />
            <div className="grid grid-cols-12 items-start gap-4">
              <div className="col-span-8 min-w-0 space-y-4">
                <QueryState query={time} label="spending over time">
                  {(t) => <PeopleOverTime report={t} compare={compare} height={220} />}
                </QueryState>
                {report.isSuccess && d.total_cents === 0 ? (
                  <p className="rounded-card border border-line bg-card p-6 text-md" data-testid="compare-empty">
                    {kind === "all" ? "Nothing spent" : `${KIND_LABELS[kind]}: nothing spent`} in {anyLabel(period)}.
                  </p>
                ) : category ? (
                  <QueryState query={inside} label="this category">
                    {(c) => (
                      <PeopleCategories
                        report={c}
                        compare={compare}
                        title={d.categories.find((r) => r.key === category)?.label ?? "Category"}
                        aside={
                          <button type="button" className="text-sm font-semibold text-primary" onClick={() => compare.openCategory(null)}>
                            All categories
                          </button>
                        }
                      />
                    )}
                  </QueryState>
                ) : (
                  <PeopleCategories report={d} compare={compare} title="By category" onOpen={compare.openCategory} />
                )}
              </div>
              <div className="col-span-4 min-w-0">{d.total_cents > 0 && <Differences report={d} compare={compare} />}</div>
            </div>
          </>
        )}
      </QueryState>
    </div>
  );
}
