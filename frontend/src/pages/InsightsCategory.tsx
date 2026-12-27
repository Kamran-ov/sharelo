import { Link, useOutletContext, useParams, useSearchParams } from "react-router-dom";

import { type GroupDetail } from "../api";
import { useMe } from "../auth";
import BudgetBars from "../components/BudgetBars";
import { ChartCard, Columns, HBars } from "../components/charts";
import Icon from "../components/Icon";
import { UnknownPerson } from "../components/PersonFilter";
import { LoadFailure, QueryState } from "../components/ui";
import { compareName, monthColumns, monthSpan, percentOf, periodLabel, periodRange, readPref, PREF_COMPARE, sharesWord, shortDate, type Compare, type Period } from "../lib/insights";
import { formatMoney } from "../lib/money";
import { lensActive, lensListLink, lensParams, lensWord, lineGroup } from "../lib/people";
import { budgetView } from "../lib/budgets";
import { categoryListLink } from "../lib/expenseFilters";
import { budgetPeriod, useBudgetStatus, useHomeIsSolo } from "./budgetQueries";
import { backQuery, useInsightsScope, usePeriod, useReport, type ReportRow } from "./useInsightsData";

const HOME = "/home/analytics/";

function monthName(p: Period) {
  return p.kind === "year" ? String(p.year) : periodLabel(p).split(" ")[0];
}

export function DrillHeader({ title, sub, back }: { title: string; sub: string; back: string }) {
  return (
    <div className="flex items-center gap-2">
      <Link to={back} aria-label="Back to Insights" className="flex size-11 shrink-0 items-center justify-center text-ink">
        <Icon name="chevronLeft" size={22} />
      </Link>
      <div className="flex min-w-0 flex-col">
        <h2 className="break-words font-heading text-xl font-semibold">{title}</h2>
        <span className="text-xs text-muted">{sub}</span>
      </div>
    </div>
  );
}

export function TopList({ title, rows }: { title: string; rows: ReportRow[] }) {
  return (
    <section aria-label={title} className="rounded-card border border-line bg-card">
      <h2 className="px-4 pb-1.5 pt-3.5 font-heading text-md font-semibold">{title}</h2>
      <ul>
        {rows.map((t) => (
          <li key={t.key} className="flex items-center justify-between gap-2 border-t border-line-subtle px-4 py-2.5 text-md" data-testid="top-row">
            <span className="flex min-w-0 flex-col">
              <span className="break-words font-medium">{t.label}</span>
              <span className="text-xs text-muted">
                {t.category} · {shortDate(t.date ?? "")}
              </span>
            </span>
            <b className="shrink-0 tabular-nums">{formatMoney(t.cents)}</b>
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function InsightsCategory() {
  const group = useOutletContext<GroupDetail>();
  const homeIsSolo = useHomeIsSolo(group);
  const { cat = "" } = useParams();
  const [params] = useSearchParams();
  const [period, , today] = usePeriod();
  const state = useInsightsScope(group, params.get("scope") === "group" ? "group" : "home");
  const { lens } = state;
  const who = lensParams(lens);
  // 051: opened from a group's own Insights (`scope=group`) the figures are that group's.
  const inGroup = params.get("scope") === "group";
  const path = inGroup ? `/groups/${group.id}/analytics/` : HOME;
  const trips = !inGroup && params.get("trips") === "spread" ? "spread" : "lines";
  const extra: Record<string, string> = { ...(inGroup ? {} : { trips }), ...who };
  const compare: Compare = period.kind === "year" ? "prev" : readPref(PREF_COMPARE, ["prev", "last_year"] as const, "prev");
  const range = periodRange(period);
  const span = monthSpan(period);

  const level1 = useReport(path, { ...range, compare, ...extra }, !state.pending);
  const subs = useReport(path, { ...range, ...extra, level: "2", category: cat }, !state.pending);
  const months = useReport(path, { ...span, by: "month", ...extra, category: cat }, !state.pending);
  const top = useReport(path, { ...range, by: "top_expenses", ...extra, category: cat }, !state.pending);
  const me = useMe();
  const budgetStatus = useBudgetStatus(budgetPeriod(period), !inGroup);
  const shown = budgetView(budgetStatus.data?.rows ?? [], { lens, me: me.data?.profile?.id ?? null, solo: homeIsSolo });
  const budget = !inGroup && shown.kind === "rows" ? shown.rows.filter((r) => String(r.category_id) === cat) : undefined;

  const mainGroupId = inGroup ? group.id : (me.data?.profile?.main_group_id ?? group.id);
  const scope = inGroup ? "group" : "home";
  const listLink = (category: string) =>
    lensActive(lens) ? lensListLink(lens, { scope, groupId: group.id, mainGroupId, range, category, group: lineGroup(scope, trips, mainGroupId) }) : categoryListLink(mainGroupId, category, range, trips);
  const row = level1.data?.rows.find((r) => r.key === cat);
  const total = row?.cents ?? 0;
  const back = `/g/${group.id}/insights?${backQuery(period, params)}`;
  const name = row?.label ?? "Category";
  const diff = row?.diff_cents ?? 0;
  const diffText = diff === 0 ? `same as ${compareName(period, compare)}` : `${formatMoney(Math.abs(diff))} ${diff > 0 ? "more" : "less"} than ${compareName(period, compare)}`;
  const cols = monthColumns(period).map((c) => ({ ...c, cents: months.data?.rows.find((r) => r.key === c.key)?.cents ?? 0, current: period.kind === "month" ? c.key === range.from.slice(0, 7) : c.key === today.slice(0, 7), name: c.key }));

  const hero = (all: number) => (
    <div className="space-y-2">
      <p className="font-heading text-[40px] font-semibold leading-none tracking-[-1px] tabular-nums" data-testid="hero-total">
        {formatMoney(total)}
      </p>
      <p className="text-sm text-muted" data-testid="hero-subtitle">
        {percentOf(total, all)} of {monthName(period)} · {diffText}
      </p>
      {total > 0 && (
        <Link to={listLink(cat)} className="inline-flex min-h-11 items-center text-sm font-semibold text-primary">
          See expenses
        </Link>
      )}
    </div>
  );

  // Who the link names is known only with the scope's people: never fetch everyone's first.
  if (state.pending) return <p className="px-5 text-muted">Loading…</p>;
  if (state.mainFailed) return <LoadFailure className="mx-5" label="insights" error={state.mainFailed.error} retrying={state.mainFailed.isFetching} onRetry={() => void state.mainFailed?.refetch()} />;
  return (
    <section className="space-y-3.5 px-5 pb-6" aria-label={name}>
      <DrillHeader title={name} sub={`${periodLabel(period)} · ${lensWord(lens) ?? sharesWord(inGroup ? group.is_solo : homeIsSolo)} · ${level1.data?.currency ?? group.currency}`} back={back} />
      {state.unknown && <UnknownPerson />}
      <QueryState
        query={level1}
        retryAlso={[subs, months, top]}
        label="this category"
        empty={() => total === 0}
        emptyText={
          <>
            {hero(level1.data?.total_cents ?? 0)}
            {budget && budget.length > 0 && <BudgetBars title="Budget" rows={budget} today={today} showName={false} />}
            <p className="rounded-card border border-line bg-card p-4 text-md">Nothing spent in {periodLabel(period)} yet.</p>
          </>
        }
      >
        {(data) => (
          <>
            {hero(data.total_cents ?? 0)}
            {budget && budget.length > 0 && <BudgetBars title="Budget" rows={budget} today={today} showName={false} />}
            <QueryState query={subs} label="sub-categories">
              {(d) => (
                <ChartCard title="Sub-categories" table={d.rows}>
                  <HBars bars={d.rows.map((r) => ({ key: r.key, label: r.label, cents: r.cents, to: /^\d+$/.test(r.key) ? listLink(r.key) : undefined }))} total={d.total_cents ?? 0} />
                </ChartCard>
              )}
            </QueryState>
            <QueryState query={months} label="months">
              {() => (
                <ChartCard title={period.kind === "month" ? "Last 6 months" : "Month by month"} table={cols.map((c) => ({ key: c.key, label: c.key, cents: c.cents }))}>
                  <Columns cols={cols} height={100} />
                </ChartCard>
              )}
            </QueryState>
            <QueryState query={top} label="biggest expenses">
              {(d) => <TopList title={`Biggest this ${period.kind}`} rows={d.rows} />}
            </QueryState>
          </>
        )}
      </QueryState>
    </section>
  );
}
