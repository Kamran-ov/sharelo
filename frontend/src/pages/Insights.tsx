import { type ReactNode } from "react";
import { Link, useOutletContext } from "react-router-dom";

import { type GroupDetail } from "../api";
import { useMe } from "../auth";
import { BudgetsCard } from "../components/BudgetBars";
import { ChartCard, Columns, HBars, RangeNotice } from "../components/charts";
import { InsightsTabs } from "../components/PersonFilter";
import { PeriodKindSwitch, PeriodStepper } from "../components/PhonePeriod";
import Icon from "../components/Icon";
import { YearReviewLink } from "../components/YearReviewParts";
import { LoadFailure, QueryState, segItem, SEG_TRACK, type LoadableQuery } from "../components/ui";
import {
  type InsightScope,
  changePercent,
  compareName,
  compareOptions,
  heroSubtitle,
  isCurrent,
  monthColumns,
  monthSpan,
  paceText,
  periodEndText,
  periodLabel,
  periodRange,
  rangeNoticeText,
  shopLink,
  signedMoney,
  subscriptionLink,
  frequencyText,
  visitsText,
  tripMeta,
  type Compare,
  type TripsMode,
  sharesWord,
} from "../lib/insights";
import { budgetView } from "../lib/budgets";
import { formatMoney } from "../lib/money";
import { lensActive, lensParams, lensQuery, lensWord } from "../lib/people";
import { budgetPeriod, useBudgetStatus, useHomeIsSolo } from "./budgetQueries";
import InsightsCompare from "./InsightsCompare";
import { InsightsControls, shopListLink } from "./InsightsControls";
import GroupInsights from "./InsightsGroup";
import { categoryBars, periodQuery, useInsightsScope, usePeriod, usePrefs, useReport, type InsightsState } from "./useInsightsData";

export { categoryBars, periodQuery, usePeriod, usePrefs, useReport, type Report, type ReportRow } from "./useInsightsData";

const HOME = "/home/analytics/";

function TripsSwitch({ value, onChange }: { value: TripsMode; onChange: (v: TripsMode) => void }) {
  const item = (v: TripsMode, label: string) => (
    <button type="button" aria-pressed={value === v} onClick={() => onChange(v)} className={`min-h-11 px-1 ${value === v ? "font-semibold text-primary" : "text-muted"}`}>
      {label}
    </button>
  );
  return (
    <span role="group" aria-label="Trips" className="flex items-center text-xs text-muted">
      Trips: {item("lines", "one line")} · {item("spread", "spread")}
    </span>
  );
}

function HomeInsights({ group, state }: { group: GroupDetail; state: InsightsState }) {
  const { lens } = state;
  const homeIsSolo = useHomeIsSolo(group);
  const base = `/g/${group.id}`;
  const [period, setPeriod, today, rangeNotice] = usePeriod();
  const { compare: savedCompare, setCompare, trips, setTrips } = usePrefs();
  const compare: Compare = period.kind === "year" ? "prev" : savedCompare;
  const range = periodRange(period);
  const yearRange = periodRange({ ...period, kind: "year" });
  const span = monthSpan(period);
  const query = `${periodQuery(period)}&trips=${trips}&scope=home${lensQuery(lens)}`;
  const who = lensParams(lens);
  const verb = lens.measure === "paid" ? "paid" : "spent";
  const controls = <InsightsControls state={state} />;

  const cats = useReport(HOME, { ...range, compare, trips, ...who });
  const fixed = useReport(HOME, { ...range, by: "fixed_flexible", ...who });
  const months = useReport(HOME, { ...span, by: "month", ...who });
  const years = useReport(HOME, { by: "year", ...who });
  const tripRows = useReport(HOME, { ...yearRange, by: "trip", ...who });
  const subs = useReport(HOME, { by: "subscriptions", ...who });
  const shops = useReport(HOME, { ...range, by: "top_merchants", ...who });
  const me = useMe();
  // Top shops always open the MAIN group's list, also when Insights is opened inside a trip.
  const mainGroupId = me.data?.profile?.main_group_id ?? group.id;
  const budgetStatus = useBudgetStatus(budgetPeriod(period));

  const label = periodLabel(period);
  const total = cats.data?.total_cents ?? 0;
  const current = isCurrent(period, today);
  const compareTotal = cats.data?.compare?.total_cents;
  const subtitle = cats.data ? heroSubtitle(period, today, compareTotal == null ? null : { name: compareName(period, compare), diff: total - compareTotal }, cats.data.per_month_cents, verb) : "";

  const monthCols = monthColumns(period).map((c) => ({ ...c, cents: months.data?.rows.find((r) => r.key === c.key)?.cents ?? 0, current: period.kind === "month" ? c.key === range.from.slice(0, 7) : c.key === today.slice(0, 7), name: c.key }));
  const monthCard = (
    <ChartCard key="months" title={period.kind === "month" ? "Last 6 months" : "Month by month"} table={monthCols.map((c) => ({ key: c.key, label: c.key, cents: c.cents }))}>
      <Columns cols={monthCols} height={period.kind === "month" ? 100 : 120} />
    </ChartCard>
  );
  const whereCard = cats.data && (
    <ChartCard key="where" title="Where it went" aside={<TripsSwitch value={trips} onChange={setTrips} />} table={cats.data.rows.filter((r) => r.cents > 0)}>
      <HBars bars={categoryBars(cats.data.rows, base, query, range)} total={total} />
    </ChartCard>
  );
  const fixedRows = fixed.data?.rows ?? [];
  const [fixedCents, flexCents] = [fixedRows.find((r) => r.key === "fixed")?.cents ?? 0, fixedRows.find((r) => r.key === "flexible")?.cents ?? 0];
  const fixedCard = (
    <ChartCard key="fixed" title="Fixed vs flexible" table={fixedRows}>
      <div className="flex h-3.5 gap-0.5" role="img" aria-label={`Fixed: ${formatMoney(fixedCents)}, Flexible: ${formatMoney(flexCents)}`}>
        {fixedCents > 0 && <span className="rounded-l-sm bg-primary" style={{ flexGrow: fixedCents }} />}
        {flexCents > 0 && <span className="rounded-r-sm bg-highlight" style={{ flexGrow: flexCents }} />}
      </div>
      <div className="flex justify-between gap-2 text-sm">
        <span className="flex items-center gap-1.5">
          <span aria-hidden="true" className="size-2.5 rounded-[3px] bg-primary" />
          Fixed <b>{formatMoney(fixedCents)}</b>
        </span>
        <span className="flex items-center gap-1.5">
          <span aria-hidden="true" className="size-2.5 rounded-[3px] bg-highlight" />
          Flexible <b>{formatMoney(flexCents)}</b>
        </span>
      </div>
      <p className="text-xs text-muted">Fixed = created by recurring rules (rent, Netflix, gym …)</p>
    </ChartCard>
  );
  const changes = cats.data?.changes ?? [];
  const changesCard = (
    <section key="changes" aria-label="Biggest changes" className="rounded-card border border-line bg-card">
      <h2 className="px-4 pb-1.5 pt-3.5 font-heading text-md font-semibold">Biggest changes vs {period.kind === "year" ? "last year" : compareName(period, compare)}</h2>
      {cats.isSuccess && changes.length === 0 && <p className="border-t border-line-subtle px-4 py-2.5 text-sm text-muted">No changes.</p>}
      <ul>
        {changes.map((c) => (
          <li key={c.key} className="flex items-center gap-2.5 border-t border-line-subtle px-4 py-2.5 text-md" data-testid="change-row">
            <span aria-hidden="true" className={(c.diff_cents ?? 0) < 0 ? "rotate-180" : ""}>
              <Icon name="arrowUp" size={16} strokeWidth={2.5} />
            </span>
            <span className="min-w-0 flex-1 break-words">{c.label}</span>
            <b className="tabular-nums">{signedMoney(c.diff_cents ?? 0)}</b>
            <span className="min-w-11 text-right text-xs text-muted">{changePercent(c.diff_cents ?? 0, c.compare_cents ?? 0)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
  const yearRows = years.data?.rows.slice(-5) ?? [];
  const yearCols = yearRows.map((r) => ({ key: r.key, label: r.key, cents: r.cents, current: r.key === String(period.year) }));
  const yearProjection = years.data?.projection_cents;
  const yearCard = (
    <ChartCard
      key="years"
      title="Year over year"
      table={yearRows}
      footer={yearProjection != null && <p className="text-xs text-muted">{today.slice(0, 4)} so far; on track for ~{formatMoney(yearProjection)}</p>}
    >
      <Columns cols={yearCols} height={100} values />
    </ChartCard>
  );
  const tripCard = (
    <section key="trips" aria-label="Trips this year" className="rounded-card border border-line bg-card">
      <h2 className="px-4 pb-1.5 pt-3.5 font-heading text-md font-semibold">Trips this year</h2>
      {tripRows.isSuccess && tripRows.data.rows.length === 0 && <p className="border-t border-line-subtle px-4 py-2.5 text-sm text-muted">No trips in {period.year}.</p>}
      <ul>
        {tripRows.data?.rows.map((t) => (
          <li key={t.key} className="border-t border-line-subtle">
            <Link to={`${base}/insights/trip/${t.key.slice(5)}?${query}&from=${yearRange.from}&to=${yearRange.to}`} className="flex min-h-11 items-center justify-between gap-2 px-4 py-2.5 text-md text-ink">
              <span className="flex min-w-0 flex-col">
                <span className="break-words font-medium">{t.label}</span>
                <span className="text-xs text-muted">{tripMeta(t.first ?? "", t.last ?? "", t.days ?? 1)}</span>
              </span>
              <span className="flex shrink-0 flex-col items-end">
                <b className="tabular-nums">{formatMoney(t.cents)}</b>
                <span className="text-xs text-muted">{formatMoney(t.per_day_cents ?? 0)} / day</span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
  const subRows = subs.data?.rows ?? [];
  const subscriptionsCard = (
    <section key="subscriptions" aria-label="Subscriptions" className="rounded-card border border-line bg-card">
      <h2 className="px-4 pt-3.5 font-heading text-md font-semibold">Subscriptions</h2>
      <p className="px-4 pb-1.5 text-sm text-muted" data-testid="subscriptions-total">
        <b className="text-ink tabular-nums">{formatMoney(subs.data?.total_cents ?? 0)}</b> / year · {formatMoney(subs.data?.per_month_cents ?? 0)} / month
      </p>
      {subs.isSuccess && subRows.length === 0 && <p className="border-t border-line-subtle px-4 py-2.5 text-sm text-muted">No active recurring rules or tracked payments.</p>}
      <ul>
        {subRows.map((r) => (
          <li key={r.key} className="border-t border-line-subtle" data-testid="subscription-row">
            <Link to={subscriptionLink(r)} className="flex min-h-11 items-center justify-between gap-2 px-4 py-2.5 text-md text-ink">
              <span className="flex min-w-0 flex-col">
                <span className="break-words font-medium">{r.label}</span>
                <span className="text-xs text-muted">
                  {frequencyText(r.frequency)}
                  {r.group_id !== mainGroupId && r.group_name ? ` · ${r.group_name}` : ""}
                </span>
              </span>
              <b className="shrink-0 tabular-nums">{formatMoney(r.cents)}</b>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
  const shopRows = shops.data?.rows ?? [];
  const shopsCard = (
    <section key="shops" aria-label="Top shops" className="rounded-card border border-line bg-card">
      <h2 className="px-4 pb-1.5 pt-3.5 font-heading text-md font-semibold">Top shops</h2>
      {shops.isSuccess && shopRows.length === 0 && <p className="border-t border-line-subtle px-4 py-2.5 text-sm text-muted">No shop expenses in {periodLabel(period)}.</p>}
      <ul>
        {shopRows.map((r) => (
          <li key={r.key} className="border-t border-line-subtle" data-testid="shop-row">
            <Link to={lensActive(lens) ? shopListLink(lens, mainGroupId, r, range) : shopLink(mainGroupId, r, range)} className="flex min-h-11 items-center justify-between gap-2 px-4 py-2.5 text-md text-ink">
              <span className="flex min-w-0 flex-col">
                <span className="break-words font-medium">{r.label}</span>
                <span className="text-xs text-muted">{visitsText(r.count)}</span>
              </span>
              <b className="shrink-0 tabular-nums">{formatMoney(r.cents)}</b>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
  const projection = cats.data?.projection_cents;
  const onTrack = current && projection != null && (
    <section key="track" aria-label="On track" className="flex items-center gap-3 rounded-card border border-line bg-card px-4 py-3.5">
      <span className="text-primary">
        <Icon name="trend" size={22} />
      </span>
      <span className="flex flex-col gap-0.5">
        <span className="text-md">
          <b>On track for ~{formatMoney(projection)}</b> {periodEndText(period)}
        </span>
        <span className="text-xs text-muted">{paceText(period, today)}</span>
      </span>
    </section>
  );

  const budgetCard = (
    <QueryState query={budgetStatus} label="budgets" loading={null}>
      {(d) => (
        <BudgetsCard
          view={budgetView(d.rows, { lens, me: me.data?.profile?.id ?? null, solo: homeIsSolo })}
          today={today}
          settings={`/g/${mainGroupId}/settings`}
          onOwn={state.setPerson}
        />
      )}
    </QueryState>
  );

  // Each card shows its own failure with Retry: zeros or "No trips" are never what a failed fetch looks like.
  const loaded = (key: string, q: LoadableQuery<unknown>, what: string, node: ReactNode) => (
    <QueryState key={key} query={q} label={what}>
      {() => node}
    </QueryState>
  );
  const guarded = {
    months: loaded("months", months, "months", monthCard),
    fixed: loaded("fixed", fixed, "fixed vs flexible", fixedCard),
    subs: loaded("subscriptions", subs, "subscriptions", subscriptionsCard),
    shops: loaded("shops", shops, "top shops", shopsCard),
    years: loaded("years", years, "year over year", yearCard),
    trips: loaded("trips", tripRows, "trips", tripCard),
  };
  const cards =
    period.kind === "month"
      ? [onTrack, whereCard, guarded.fixed, guarded.subs, guarded.shops, changesCard, guarded.months, guarded.years, guarded.trips]
      : [onTrack, guarded.months, whereCard, guarded.fixed, guarded.subs, guarded.shops, changesCard, guarded.years, guarded.trips];

  return (
    <section className="space-y-3.5 px-5 pb-6" aria-label="Insights">
      <div className="flex items-center justify-between gap-3">
        <div className="flex min-w-0 flex-col">
          <h2 className="font-heading text-xl font-semibold">Insights</h2>
          <span className="text-xs text-muted">Home + linked trips · {lensWord(lens) ?? sharesWord(homeIsSolo)} · {cats.data?.currency ?? group.currency}</span>
        </div>
        <PeriodKindSwitch period={period} today={today} onChange={setPeriod} />
      </div>
      <YearReviewLink groupId={group.id} state={state} period={period} />
      <PeriodStepper period={period} today={today} onChange={setPeriod} />
      {controls}
      {rangeNotice && <RangeNotice text={rangeNoticeText(period)} />}
      {cats.isPending && <p className="text-muted">Loading…</p>}
      {cats.isError && <LoadFailure label="insights" error={cats.error} retrying={cats.isFetching} onRetry={() => void cats.refetch()} />}
      {cats.data && (
        <div className="space-y-2">
          <p className="font-heading text-[40px] font-semibold leading-none tracking-[-1px] tabular-nums" data-testid="hero-total">
            {formatMoney(total)}
          </p>
          <p className="text-sm text-muted" data-testid="hero-subtitle">
            {subtitle}
          </p>
          <div role="group" aria-label="Compare" className="flex flex-wrap gap-1.5">
            {compareOptions(period).map((o) => (
              <button
                key={o.value}
                type="button"
                aria-pressed={compare === o.value}
                onClick={() => setCompare(o.value)}
                className={`min-h-8 rounded-pill border px-3 text-xs ${compare === o.value ? "border-highlight bg-highlight-soft font-semibold text-primary" : "border-line bg-card text-muted"}`}
              >
                {o.label}
              </button>
            ))}
          </div>
        </div>
      )}
      {cats.data && budgetCard}
      {cats.isSuccess && total === 0 && <p className="rounded-card border border-line bg-card p-4 text-md">{lens.person ? `Nothing for ${lens.person.label} in ${label}.` : `Nothing ${verb} in ${label} yet.`}</p>}
      {cats.data && total > 0 && cards}
    </section>
  );
}

/** Segmented "This group | Home" (051); remembered per device. */
export function ScopeSwitch({ value, onChange }: { value: InsightScope; onChange: (v: InsightScope) => void }) {
  return (
    <div role="group" aria-label="Insights scope" className={SEG_TRACK}>
      {(["group", "home"] as const).map((v) => (
        <button key={v} type="button" aria-pressed={value === v} className={segItem(value === v)} onClick={() => onChange(v)}>
          {v === "group" ? "This group" : "Home"}
        </button>
      ))}
    </div>
  );
}

export default function Insights() {
  const group = useOutletContext<GroupDetail>();
  const state = useInsightsScope(group);
  const { me, pending, mainFailed, options, needsMain, scope, change } = state;
  // Wait for /me: choosing a scope before it is known would fetch the wrong scope's figures first.
  // The same for Home's people, so the page never flashes everyone's figures for one person's.
  if (me.isPending || pending) return <p className="px-5 text-muted">Loading…</p>;
  if (mainFailed) return <LoadFailure className="mx-5" label="insights" error={mainFailed.error} retrying={mainFailed.isFetching} onRetry={() => void mainFailed.refetch()} />;
  return (
    <div className="space-y-3.5">
      {options.length > 1 && (
        <div className="px-5">
          <ScopeSwitch value={scope} onChange={change} />
        </div>
      )}
      {needsMain && (
        <div className="px-5">
          <section aria-label="Home Insights" className="flex items-center justify-between gap-3 rounded-card border border-line bg-card px-4 py-3" data-testid="needs-main">
            <span className="text-sm">Choose your main group to see Home Insights</span>
            <Link to="/account#main-group" className="flex min-h-11 shrink-0 items-center font-semibold text-primary">
              Choose
            </Link>
          </section>
        </div>
      )}
      {state.people.length > 1 && (
        <div className="px-5">
          <InsightsTabs compare={state.compareTab} onChange={state.setTab} />
        </div>
      )}
      {scope === "group" ? <GroupInsights group={group} state={state} /> : state.compareTab ? <InsightsCompare group={group} state={state} /> : <HomeInsights group={group} state={state} />}
    </div>
  );
}
