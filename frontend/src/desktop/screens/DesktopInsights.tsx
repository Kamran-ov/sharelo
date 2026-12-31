// Ticket 054: Insights as a desktop dashboard. Same API and the same hooks as the phone pages
// (`pages/useInsightsData.ts`), so the default period and every figure match the phone; only the
// layout differs: KPI strip, a large over-time chart beside "Where it went", details below, and
// drill-down in a side panel (`desktop/insights/InsightsPanel.tsx`). Rules: docs/design/desktop.md.
import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Link, useOutletContext, useSearchParams } from "react-router-dom";

import { api, type CategoryNode, type GroupDetail } from "../../api";
import { BudgetsCard } from "../../components/BudgetBars";
import { ChartCard } from "../../components/charts";
import Icon from "../../components/Icon";
import { LookAheadCard } from "../../components/LookAhead";
import { CompareLink, InsightsTabs, PersonFilter, UnknownPerson } from "../../components/PersonFilter";
import { YearReviewLink } from "../../components/YearReviewParts";
import { LoadFailure, LoadingBlock, QueryState, segItem, SEG_TRACK, INPUT } from "../../components/ui";
import { budgetListLink, budgetView, type BudgetStatusRow } from "../../lib/budgets";
import { toSearch, type Filters } from "../../lib/expenseFilters";
import {
  anyLabel,
  anyRange,
  changePercent,
  compareName,
  compareOptions,
  currentPeriod,
  daySpanText,
  frequencyText,
  isCurrent,
  isCurrentOrLater,
  monthColumns,
  monthKeyName,
  monthSpan,
  periodEndText,
  periodRange,
  rangeMonths,
  reviewable,
  sharesWord,
  shiftPeriod,
  shopLink,
  shortDate,
  signedMoney,
  spansThirteenMonths,
  subscriptionLink,
  tripMeta,
  visitsText,
  type AnyPeriod,
  type Compare,
  type InsightScope,
  type TripsMode,
} from "../../lib/insights";
import { expectedText, hasLookAhead } from "../../lib/lookAhead";
import { formatMoney } from "../../lib/money";
import { lensActive, lensListLink, lensParams, lensWord } from "../../lib/people";
import { budgetPeriod, useBudgetStatus, useHomeIsSolo } from "../../pages/budgetQueries";
import { isTripKey, useInsightsScope, useLookAhead, usePeriodState, usePrefs, useReport, type InsightsState, type ReportRow } from "../../pages/useInsightsData";
import { shopListLink } from "../../pages/InsightsControls";
import DesktopCompare from "../insights/DesktopCompare";
import { RankedBars, SplitBar, TimeChart, type Mark } from "../insights/charts";
import InsightsPanel, { panelParam, parsePanel, type PanelContext, type PanelKey } from "../insights/InsightsPanel";
import { budgetCounts, KpiStrip, type Tile } from "../insights/KpiStrip";
import { useCategories } from "../../lib/categories";

const HOME = "/home/analytics/";

export default function DesktopInsights() {
  const group = useOutletContext<GroupDetail>();
  const s = useInsightsScope(group);
  // Wait for /me: choosing a scope before it is known would fetch the wrong scope's figures first.
  // The same for Home's people (063), so one person's page never flashes everyone's figures.
  if (s.me.isPending || s.pending) return <LoadingBlock label="insights" />;
  if (s.mainFailed) return <LoadFailure label="insights" error={s.mainFailed.error} retrying={s.mainFailed.isFetching} onRetry={() => void s.mainFailed?.refetch()} />;
  const scopeSwitch = s.options.length > 1 && <ScopeSwitch value={s.scope} onChange={s.change} />;
  return (
    <div data-desktop-screen="insights" className="space-y-4" data-testid="desktop-insights">
      {s.needsMain && (
        <section aria-label="Home Insights" className="flex items-center justify-between gap-3 rounded-card border border-line bg-card px-4 py-3" data-testid="needs-main">
          <span className="text-sm">Choose your main group to see Home Insights</span>
          <Link to="/account#main-group" className="font-semibold text-primary">
            Choose
          </Link>
        </section>
      )}
      {s.scope === "home" ? (
        <Dashboard key="home" group={group} state={s} scope="home" path={HOME} mainGroupId={s.mainGroupId ?? group.id} scopeSwitch={scopeSwitch} />
      ) : (
        <GroupDashboard group={group} state={s} mainGroupId={s.mainGroupId ?? group.id} scopeSwitch={scopeSwitch} />
      )}
    </div>
  );
}

/** The group scope needs its span first (051: a past trip opens on its last month). */
function GroupDashboard({ group, state, mainGroupId, scopeSwitch }: { group: GroupDetail; state: InsightsState; mainGroupId: number; scopeSwitch: ReactNode }) {
  const path = `/groups/${group.id}/analytics/`;
  const span = useReport(path, { by: "day", ...lensParams(state.lens) });
  return (
    <QueryState query={span} label="insights">
      {(d) => <Dashboard key="group" group={group} state={state} scope="group" path={path} mainGroupId={mainGroupId} scopeSwitch={scopeSwitch} span={d} />}
    </QueryState>
  );
}

function ScopeSwitch({ value, onChange }: { value: InsightScope; onChange: (v: InsightScope) => void }) {
  return (
    <div role="group" aria-label="Insights scope" className={`${SEG_TRACK} w-[200px]`}>
      {(["group", "home"] as const).map((v) => (
        <button key={v} type="button" aria-pressed={value === v} className={segItem(value === v)} onClick={() => onChange(v)}>
          {v === "group" ? "This group" : "Home"}
        </button>
      ))}
    </div>
  );
}

type Span = { from?: string | null; to?: string | null; rows: ReportRow[]; days?: number | null; per_day_cents?: number | null; tallest?: string[] | null };

function Card({ title, aside, className = "", children, label }: { title: string; aside?: ReactNode; className?: string; children: ReactNode; label?: string }) {
  return (
    <section aria-label={label ?? title} className={`min-w-0 rounded-card border border-line bg-card ${className}`}>
      <div className="flex items-center justify-between gap-2 px-4 pb-1.5 pt-3.5">
        <h2 className="font-heading text-md font-semibold">{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  );
}

function Dashboard({ group, state, scope, path, mainGroupId, scopeSwitch, span }: { group: GroupDetail; state: InsightsState; scope: "home" | "group"; path: string; mainGroupId: number; scopeSwitch: ReactNode; span?: Span }) {
  const home = scope === "home";
  const { lens, compareTab } = state;
  const who = lensParams(lens);
  const verb = lens.measure === "paid" ? "paid" : "spent";
  const homeIsSolo = useHomeIsSolo(group);
  const [params, setParams] = useSearchParams();
  const { period, invalid, setPeriod, today } = usePeriodState(home ? undefined : (span?.to ?? null));
  const { compare: savedCompare, setCompare, trips, setTrips } = usePrefs();
  const isRange = period.kind === "range";
  const compare: Compare = period.kind === "year" ? "prev" : savedCompare;
  const range = anyRange(period);
  const yearRange = period.kind === "range" ? range : periodRange({ ...period, kind: "year" });
  const tripsParam: Record<string, string> = home ? { trips } : {};
  const dayRows = span?.rows ?? [];
  const byDay = !home && dayRows.length > 0;
  const showYears = home || spansThirteenMonths(span?.from, span?.to);

  // The same requests as the phone (054 KEY): by=category with the period and, for a whole
  // month/year, the remembered compare; Home adds `trips`.
  const cats = useReport(path, isRange ? { ...range, ...tripsParam, ...who } : { ...range, compare, ...tripsParam, ...who }, !compareTab);
  const other = useReport(path, { ...range, compare: compare === "prev" ? "last_year" : "prev", ...tripsParam, ...who }, !compareTab && period.kind === "month");
  // Month view's average is its year's (the figure the phone's year view shows).
  const yearAvg = useReport(path, { ...yearRange, compare: "prev", ...tripsParam, ...who }, !compareTab && period.kind === "month");
  const fixed = useReport(path, { ...range, by: "fixed_flexible", ...who }, !compareTab);
  const monthsSpan = period.kind === "month" ? monthSpan(period, 12) : range;
  const months = useReport(path, { ...monthsSpan, by: "month", ...who }, !compareTab && !byDay);
  const years = useReport(path, { by: "year", ...who }, !compareTab && showYears);
  const tripRows = useReport(HOME, { ...yearRange, by: "trip", ...who }, !compareTab && home);
  const subs = useReport(HOME, { by: "subscriptions", ...who }, !compareTab && home);
  const shops = useReport(HOME, { ...range, by: "top_merchants", ...who }, !compareTab && home);
  const budgetStatus = useBudgetStatus(budgetPeriod(period), home && !compareTab);
  const ahead = period.kind === "month" && isCurrent(period, today);
  const look = useLookAhead(path, who, ahead && !compareTab);
  const tree = useCategories(group.id, home);

  const panel = parsePanel(params.get("panel"));
  // Opening pushes a history entry, so Back closes the panel; closing replaces it.
  const openPanel = (p: PanelKey) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.set("panel", panelParam(p));
        return next;
      },
      { replace: panel !== null },
    );
  const closePanel = () =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.delete("panel");
        return next;
      },
      { replace: true },
    );

  const currency = cats.data?.currency ?? group.currency;
  const total = cats.data?.total_cents ?? 0;
  const label = anyLabel(period);
  const ofCompare = (mode: Compare) => (compare === mode ? cats.data : other.data);
  const fixedRows = fixed.data?.rows ?? [];
  const fixedCents = fixedRows.find((r) => r.key === "fixed")?.cents ?? 0;
  const flexCents = fixedRows.find((r) => r.key === "flexible")?.cents ?? 0;

  // ---- KPI strip ----
  const expensesFilter: Filters = { ...range, ...(home ? { home: true } : {}) };
  const listTarget = { scope, groupId: group.id, mainGroupId, range };
  const totalLink = lensActive(lens) ? lensListLink(lens, listTarget) : `/g/${home ? mainGroupId : group.id}/expenses?${toSearch(expensesFilter).toString()}`;
  const noCompare = "Compare needs a whole month or year";
  const compareTile = (key: string, mode: Compare, title: string): Tile => {
    const data = ofCompare(mode);
    const c = data?.compare?.total_cents;
    if (isRange) return { key, label: title, value: "", reason: noCompare };
    if (c == null) return { key, label: title, value: "…" };
    return { key, label: title, value: signedMoney(total - c), sub: [changePercent(total - c, c), `${formatMoney(c)} then`].filter(Boolean).join(" · ") };
  };
  const tiles: Tile[] = [{ key: "total", label: `${lens.measure === "paid" ? "Paid" : "Spent"} · ${label}`, value: formatMoney(total), sub: `${currency} · ${lensWord(lens) ?? sharesWord(home ? homeIsSolo : group.is_solo)}`, to: totalLink }];
  if (period.kind === "year") tiles.push(compareTile("prev", "prev", `vs ${period.year - 1}`));
  else if (period.kind === "month") {
    tiles.push(compareTile("prev", "prev", `vs ${compareName(period, "prev")}`));
    tiles.push(compareTile("last_year", "last_year", `vs ${compareName(period, "last_year")}`));
  } else {
    tiles.push(compareTile("prev", "prev", "vs last period"));
    tiles.push(compareTile("last_year", "last_year", "vs last year"));
  }
  if (byDay) {
    tiles.push({ key: "average", label: "Average a day", value: formatMoney(span?.per_day_cents ?? 0), sub: daySpanText(span?.from ?? "", span?.to ?? "", span?.days ?? 0) });
  } else if (period.kind === "year") {
    tiles.push({ key: "average", label: "Average a month", value: formatMoney(cats.data?.per_month_cents ?? 0), sub: String(period.year) });
  } else if (period.kind === "month") {
    tiles.push({ key: "average", label: "Average a month", value: yearAvg.data ? formatMoney(yearAvg.data.per_month_cents ?? 0) : "…", sub: `in ${period.year}` });
  } else {
    tiles.push({ key: "average", label: "Average a month", value: "", reason: "Averages need a whole year" });
  }
  const budgets = budgetView(budgetStatus.data?.rows ?? [], { lens, me: state.me.data?.profile?.id ?? null, solo: homeIsSolo });
  const budgetRows = budgets.kind === "rows" ? budgets.rows : [];
  if (home && period.kind === "month" && budgetStatus.isSuccess && budgetRows.length > 0) {
    const counts = budgetCounts(budgetRows);
    tiles.push({ key: "budgets", label: "Budgets", value: counts.value, sub: counts.sub, onClick: () => document.getElementById("insights-budgets")?.scrollIntoView?.({ block: "center" }) });
  } else if (ahead && look.data && hasLookAhead(look.data, home ? null : group)) {
    const end = look.data.expected;
    tiles.push({ key: "expected", label: `Expected ${periodEndText(period)}`, value: end ? `~${formatMoney(end.cents)}` : formatMoney(look.data.known_end_cents), sub: end ? expectedText(look.data) : "at least: spent and known payments" });
  }

  // ---- over time ----
  const selectedMonth = period.kind === "month" ? range.from.slice(0, 7) : null;
  const monthKeys = period.kind === "month" ? monthColumns(period, 12) : period.kind === "year" ? monthColumns(period) : rangeMonths(range.from, range.to);
  const monthMarks: Mark[] = monthKeys.map((c) => ({ key: c.key, label: period.kind === "year" ? monthKeyName(c.key).slice(0, 3) : c.label, name: monthKeyName(c.key), cents: months.data?.rows.find((r) => r.key === c.key)?.cents ?? 0, selected: c.key === selectedMonth }));
  const tallest = span?.tallest ?? [];
  const dayMarks: Mark[] = dayRows.map((r) => ({ key: r.key, label: String(Number(r.key.slice(8, 10))), name: `${shortDate(r.key)} ${r.key.slice(0, 4)}`, cents: r.cents, selected: tallest.includes(r.key) }));
  const selectMonth = (m: Mark) => setPeriod({ kind: "month", year: Number(m.key.slice(0, 4)), month: Number(m.key.slice(5, 7)) });
  const overTime = byDay ? (
    <ChartCard title="By day" table={dayRows.map((r) => ({ key: r.key, label: r.key, cents: r.cents }))} aside={<span className="text-xs text-muted">{daySpanText(span?.from ?? "", span?.to ?? "", span?.days ?? 0)}</span>}>
      <TimeChart label="Spending by day" marks={dayMarks} onSelect={(m) => openPanel({ kind: "day", day: m.key })} />
      <p className="text-xs text-muted">Darker: the tallest days. Choose a day to see its expenses.</p>
    </ChartCard>
  ) : (
    <QueryState query={months} label="spending over time">
      {() => (
        <ChartCard title="Spending over time" table={monthMarks.map((m) => ({ key: m.key, label: m.name, cents: m.cents }))} aside={<span className="text-xs text-muted">Choose a month to open it</span>}>
          <TimeChart label="Spending by month" marks={monthMarks} onSelect={selectMonth} />
        </ChartCard>
      )}
    </QueryState>
  );

  // ---- where it went ----
  const catMarks: Mark[] = (cats.data?.rows ?? []).filter((r) => r.cents > 0).map((r) => ({ key: r.key, label: r.label, name: r.label, cents: r.cents, tag: isTripKey(r.key) ? "trip" : undefined }));
  const openRow = (key: string) => {
    if (isTripKey(key)) openPanel({ kind: "trip", id: key.slice(5), ...range });
    else if (/^\d+$/.test(key)) openPanel({ kind: "category", id: key, child: null, trips });
  };
  const tripsSwitch = home && (
    <span role="group" aria-label="Trips" className="flex items-center gap-1 text-xs text-muted">
      Trips:
      {(["lines", "spread"] as TripsMode[]).map((v) => (
        <button key={v} type="button" aria-pressed={trips === v} onClick={() => setTrips(v)} className={`px-1 ${trips === v ? "font-semibold text-primary" : ""}`}>
          {v === "lines" ? "one line" : "spread"}
        </button>
      ))}
    </span>
  );
  const where = (
    <ChartCard title="Where it went" aside={tripsSwitch} table={(cats.data?.rows ?? []).filter((r) => r.cents > 0)}>
      <div className="max-h-[300px] overflow-y-auto">
        <RankedBars label="Where it went" marks={catMarks} total={total} onOpen={(m) => openRow(m.key)} />
      </div>
    </ChartCard>
  );

  // ---- details ----
  const changes = cats.data?.changes ?? [];
  const changesCard = (
    <Card title={period.kind === "range" ? "Biggest changes" : `Biggest changes vs ${period.kind === "year" ? "last year" : compareName(period, compare)}`} label="Biggest changes">
      {period.kind === "month" && (
        <div role="group" aria-label="Compare" className="flex flex-wrap gap-1.5 px-4 pb-2">
          {compareOptions(period).map((o) => (
            <button key={o.value} type="button" aria-pressed={compare === o.value} onClick={() => setCompare(o.value)} className={`min-h-7 rounded-pill border px-3 text-xs ${compare === o.value ? "border-highlight bg-highlight-soft font-semibold text-primary" : "border-line text-muted"}`}>
              {o.label}
            </button>
          ))}
        </div>
      )}
      {isRange && <p className="border-t border-line-subtle px-4 py-2.5 text-sm text-muted">{noCompare}.</p>}
      {!isRange && cats.isSuccess && changes.length === 0 && <p className="border-t border-line-subtle px-4 py-2.5 text-sm text-muted">No changes.</p>}
      <ul>
        {changes.map((c) => (
          <li key={c.key} className="border-t border-line-subtle" data-testid="change-row">
            <button type="button" className="flex w-full items-center gap-2.5 px-4 py-2 text-left text-sm hover:bg-sunken" onClick={() => openRow(c.key)}>
              <span aria-hidden="true" className={(c.diff_cents ?? 0) < 0 ? "rotate-180" : ""}>
                <Icon name="arrowUp" size={14} strokeWidth={2.5} />
              </span>
              <span className="min-w-0 flex-1 break-words">{c.label}</span>
              <b className="tabular-nums">{signedMoney(c.diff_cents ?? 0)}</b>
              <span className="min-w-11 text-right text-xs text-muted">{changePercent(c.diff_cents ?? 0, c.compare_cents ?? 0)}</span>
            </button>
          </li>
        ))}
      </ul>
    </Card>
  );
  const fixedCard = (
    <QueryState query={fixed} label="fixed vs flexible">
      {(d) => (
        <ChartCard title="Fixed vs flexible" table={d.rows}>
          <SplitBar fixed={fixedCents} flexible={flexCents} onOpenFixed={fixedCents > 0 ? () => openPanel({ kind: "fixed" }) : undefined} />
          <p className="text-xs text-muted">Fixed = created by recurring rules (rent, Netflix, gym …)</p>
        </ChartCard>
      )}
    </QueryState>
  );
  const parentOf = (id: number) => (tree.data ?? []).find((p) => p.id === id || p.children.some((c) => c.id === id));
  // Rows of the shown month open the drill-down panel; a yearly row counts another range than the
  // page, so it opens the list itself. Both count linked trips spread, as the budget does (029).
  const rowAction = (r: BudgetStatusRow) => {
    const parent = parentOf(r.category_id);
    const style = "text-xs font-semibold text-primary";
    if (r.period === "yearly" && period.kind !== "year") {
      return (
        <Link to={budgetListLink(r, mainGroupId)} className={style}>
          Show expenses
        </Link>
      );
    }
    return (
      parent && (
        <button type="button" className={style} onClick={() => openPanel({ kind: "category", id: String(parent.id), child: parent.id === r.category_id ? null : String(r.category_id), trips: "spread" })}>
          Show expenses
        </button>
      )
    );
  };
  const budgetsCard = home && period.kind !== "range" && (
    <QueryState query={budgetStatus} label="budgets">
      {() => <BudgetsCard view={budgets} today={today} settings={`/g/${mainGroupId}/settings?section=budgets`} onOwn={state.setPerson} action={rowAction} />}
    </QueryState>
  );
  const yearsCard = showYears && (
    <QueryState query={years} label="year over year">
      {(d) => {
        const rows = d.rows.slice(-5);
        const marks: Mark[] = rows.map((r) => ({ key: r.key, label: r.key, name: r.key, cents: r.cents, selected: period.kind === "year" && r.key === String(period.year) }));
        return (
          <ChartCard title="Year over year" table={rows}>
            <TimeChart label="Spending by year" height={120} marks={marks} onSelect={(m) => setPeriod({ kind: "year", year: Number(m.key), month: 1 })} />
          </ChartCard>
        );
      }}
    </QueryState>
  );
  const shopsCard = home && (
    <QueryState query={shops} label="top shops">
      {(d) => (
        <Card title="Top shops">
          {shops.isSuccess && d.rows.length === 0 && <p className="border-t border-line-subtle px-4 py-2.5 text-sm text-muted">No shop expenses in {label}.</p>}
          <ul>
            {d.rows.map((r) => (
              <li key={r.key} className="border-t border-line-subtle" data-testid="shop-row">
                <Link to={lensActive(lens) ? shopListLink(lens, mainGroupId, r, range) : shopLink(mainGroupId, r, range)} className="flex items-center justify-between gap-2 px-4 py-2 text-sm text-ink hover:bg-sunken">
                  <span className="min-w-0 break-words">
                    <span className="font-medium">{r.label}</span> <span className="text-xs text-muted">· {visitsText(r.count)}</span>
                  </span>
                  <b className="shrink-0 tabular-nums">{formatMoney(r.cents)}</b>
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </QueryState>
  );
  const subsCard = home && (
    <QueryState query={subs} label="subscriptions">
      {(d) => (
        <Card title="Subscriptions" aside={<span className="text-xs text-muted tabular-nums">{formatMoney(d.total_cents ?? 0)} / year · {formatMoney(d.per_month_cents ?? 0)} / month</span>}>
          {subs.isSuccess && d.rows.length === 0 && <p className="border-t border-line-subtle px-4 py-2.5 text-sm text-muted">No active recurring rules or tracked payments.</p>}
          <ul>
            {d.rows.map((r) => (
              <li key={r.key} className="border-t border-line-subtle" data-testid="subscription-row">
                <Link to={subscriptionLink(r)} className="flex items-center justify-between gap-2 px-4 py-2 text-sm text-ink hover:bg-sunken">
                  <span className="min-w-0 break-words">
                    <span className="font-medium">{r.label}</span>{" "}
                    <span className="text-xs text-muted">
                      · {frequencyText(r.frequency)}
                      {r.group_id !== mainGroupId && r.group_name ? ` · ${r.group_name}` : ""}
                    </span>
                  </span>
                  <b className="shrink-0 tabular-nums">{formatMoney(r.cents)}</b>
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </QueryState>
  );
  const tripsCard = home && (
    <QueryState query={tripRows} label="trips">
      {(d) => (
        <Card title={period.kind === "range" ? "Trips in this range" : `Trips in ${yearRange.from.slice(0, 4)}`} label="Trips">
          {tripRows.isSuccess && d.rows.length === 0 && <p className="border-t border-line-subtle px-4 py-2.5 text-sm text-muted">No trips.</p>}
          <ul>
            {d.rows.map((t) => (
              <li key={t.key} className="border-t border-line-subtle">
                <button type="button" className="flex w-full items-center justify-between gap-2 px-4 py-2 text-left text-sm hover:bg-sunken" onClick={() => openPanel({ kind: "trip", id: t.key.slice(5), ...yearRange })}>
                  <span className="min-w-0 break-words">
                    <span className="font-medium">{t.label}</span> <span className="text-xs text-muted">· {tripMeta(t.first ?? "", t.last ?? "", t.days ?? 1)}</span>
                  </span>
                  <span className="shrink-0 text-right">
                    <b className="tabular-nums">{formatMoney(t.cents)}</b> <span className="text-xs text-muted">{formatMoney(t.per_day_cents ?? 0)} / day</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </QueryState>
  );
  const lookAheadCard = ahead && period.kind === "month" && (
    <QueryState query={look} label="look ahead">
      {(d) => <LookAheadCard data={d} by={periodEndText(period)} here={home ? mainGroupId : group.id} group={home ? null : group} measure={lens.measure} />}
    </QueryState>
  );
  const membersCard = state.people.length > 1 && <CompareLink onOpen={() => state.setTab(true)} />;

  const ctx: PanelContext = { scope, group, mainGroupId, path, range, rangeLabel: label, currency, fixedCents, dayRows, lens };
  const empty = cats.isSuccess && total === 0;

  return (
    <section aria-label="Insights" className="space-y-4">
      <Header
        title={home ? "Insights" : group.name}
        sub={compareTab ? `${home ? "Trips in their categories" : "This group"} · ${group.currency}` : `${home ? "Home + linked trips" : "This group"} · ${lensWord(lens) ?? sharesWord(home ? homeIsSolo : group.is_solo)} · ${currency}`}
        scopeSwitch={scopeSwitch}
        period={period}
        setPeriod={setPeriod}
        today={today}
        invalid={invalid}
        rawRange={{ from: params.get("from") ?? "", to: params.get("to") ?? "" }}
        rangeView={params.get("view") === "range"}
      />
      {(home || reviewable(span?.days)) && (
        <div className="w-[280px]">
          <YearReviewLink groupId={group.id} state={state} period={period} />
        </div>
      )}
      {state.people.length > 1 && (
        <div className="flex flex-wrap items-center gap-4">
          <div className="w-[320px]">
            <InsightsTabs compare={compareTab} onChange={state.setTab} />
          </div>
          {!compareTab && (
            <div className="min-w-[420px] max-w-[640px] flex-1">
              <PersonFilter people={state.people} lens={lens} onPerson={state.setPerson} onMeasure={state.setMeasure} />
            </div>
          )}
        </div>
      )}
      {!compareTab && state.unknown && <UnknownPerson />}
      {compareTab ? <DesktopCompare group={group} state={state} period={period} /> : (
      <QueryState query={cats} label="insights">
        {() => (
          <>
            <KpiStrip tiles={tiles} />
            {empty ? (
              <>
                <p className="rounded-card border border-line bg-card p-6 text-md" data-testid="insights-empty">
                  {lens.person ? `Nothing for ${lens.person.label} in ${label}.` : `Nothing ${verb} in ${label} yet.`}
                </p>
                {lookAheadCard && <div className="max-w-[640px]">{lookAheadCard}</div>}
              </>
            ) : (
              <>
                <div className="grid grid-cols-12 gap-4">
                  <div className="col-span-8 min-w-0" data-testid="over-time">
                    {overTime}
                  </div>
                  <div className="col-span-4 min-w-0" data-testid="where-it-went">
                    {where}
                  </div>
                </div>
                <div className="grid grid-cols-3 items-start gap-4">
                  {lookAheadCard}
                  {changesCard}
                  {fixedCard}
                  {budgetsCard}
                  {yearsCard}
                  {shopsCard}
                  {subsCard}
                  {tripsCard}
                  {membersCard}
                </div>
              </>
            )}
          </>
        )}
      </QueryState>
      )}
      {!compareTab && panel && <InsightsPanel key={params.get("panel")} ctx={ctx} panel={panel} onClose={closePanel} onChange={openPanel} />}
    </section>
  );
}

function Header({
  title,
  sub,
  scopeSwitch,
  period,
  setPeriod,
  today,
  invalid,
  rawRange,
  rangeView,
}: {
  title: string;
  sub: string;
  scopeSwitch: ReactNode;
  period: AnyPeriod;
  setPeriod: (p: AnyPeriod) => void;
  today: string;
  invalid: string | null;
  rawRange: { from: string; to: string };
  rangeView: boolean;
}) {
  const kind = rangeView ? "range" : period.kind;
  const range = anyRange(period);
  const choose = (k: "month" | "year" | "range") => {
    if (k === "range") setPeriod({ kind: "range", ...range });
    else setPeriod(currentPeriod(k, today));
  };
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 flex-col">
          <h1 className="break-words font-heading text-2xl font-semibold" data-testid="insights-title">
            {title}
          </h1>
          <span className="text-xs text-muted">{sub}</span>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {scopeSwitch}
          <div role="group" aria-label="Period" className={`${SEG_TRACK} w-[240px]`}>
            {(["month", "year", "range"] as const).map((k) => (
              <button key={k} type="button" aria-pressed={kind === k} className={segItem(kind === k)} onClick={() => choose(k)}>
                {k === "month" ? "Month" : k === "year" ? "Year" : "Range"}
              </button>
            ))}
          </div>
          {kind === "range" ? (
            <div className="flex items-center gap-2 text-sm">
              <label className="flex items-center gap-1.5">
                From
                <input type="date" className={`${INPUT} w-[150px]`} value={rawRange.from} onChange={(e) => setPeriod({ kind: "range", from: e.target.value, to: rawRange.to })} />
              </label>
              <label className="flex items-center gap-1.5">
                To
                <input type="date" className={`${INPUT} w-[150px]`} value={rawRange.to} onChange={(e) => setPeriod({ kind: "range", from: rawRange.from, to: e.target.value })} />
              </label>
            </div>
          ) : (
            period.kind !== "range" && (
              <div className="flex items-center gap-1">
                <button type="button" aria-label={period.kind === "month" ? "Previous month" : "Previous year"} className="flex size-10 items-center justify-center rounded-md hover:bg-sunken" onClick={() => setPeriod(shiftPeriod(period, -1))}>
                  <Icon name="chevronLeft" size={20} />
                </button>
                <span className="min-w-[9rem] text-center text-md font-semibold" data-testid="period">
                  {anyLabel(period)}
                </span>
                <button
                  type="button"
                  aria-label={period.kind === "month" ? "Next month" : "Next year"}
                  className="flex size-10 items-center justify-center rounded-md hover:bg-sunken disabled:text-muted disabled:opacity-50"
                  disabled={isCurrentOrLater(period, today)}
                  onClick={() => setPeriod(shiftPeriod(period, 1))}
                >
                  <Icon name="chevronRight" size={20} />
                </button>
              </div>
            )
          )}
          {kind === "range" && period.kind === "range" && (
            <span className="text-md font-semibold" data-testid="period">
              {anyLabel(period)}
            </span>
          )}
        </div>
      </div>
      {invalid && (
        <p role="alert" className="rounded-card border border-danger bg-card px-4 py-2 text-sm text-danger" data-testid="range-invalid">
          That range is not valid: {invalid} — showing {anyLabel(period)}.
        </p>
      )}
    </div>
  );
}
