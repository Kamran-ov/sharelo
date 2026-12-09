// Insights for ONE group (051): that group's own numbers from `groups/{id}/analytics/` — every
// member's owed share, as the group report counts them. Home cards (trips, subscriptions, shops,
// budgets) live in the Home scope only.
import { useState } from "react";

import { type GroupDetail } from "../api";
import { ChartCard, Columns, HBars, RangeNotice } from "../components/charts";
import Icon from "../components/Icon";
import { LoadFailure, QueryState, segItem, SEG_TRACK } from "../components/ui";
import {
  changePercent,
  compareName,
  compareOptions,
  currentPeriod,
  daySpanText,
  heroSubtitle,
  isCurrent,
  isCurrentOrLater,
  monthColumns,
  monthSpan,
  paceText,
  periodEndText,
  periodLabel,
  periodRange,
  rangeNoticeText,
  sharesWord,
  shiftPeriod,
  shortDate,
  signedMoney,
  spansThirteenMonths,
  type Compare,
} from "../lib/insights";
import { formatMoney } from "../lib/money";
import { categoryBars, periodQuery, usePeriod, usePrefs, useReport, type ReportRow } from "./useInsightsData";

export default function GroupInsights({ group }: { group: GroupDetail }) {
  const path = `/groups/${group.id}/analytics/`;
  const span = useReport(path, { by: "day" });
  return (
    <QueryState query={span} label="insights">
      {(data) => <GroupCards group={group} path={path} first={data.from ?? null} last={data.to ?? null} dayRows={data.rows ?? []} days={data.days ?? 0} perDay={data.per_day_cents ?? null} tallest={data.tallest ?? []} />}
    </QueryState>
  );
}

function GroupCards({
  group,
  path,
  first,
  last,
  dayRows,
  days,
  perDay,
  tallest,
}: {
  group: GroupDetail;
  path: string;
  first: string | null;
  last: string | null;
  dayRows: ReportRow[];
  days: number;
  perDay: number | null;
  tallest: string[];
}) {
  const base = `/g/${group.id}`;
  const [period, setPeriod, today, rangeNotice] = usePeriod(last);
  const { compare: savedCompare, setCompare } = usePrefs();
  const compare: Compare = period.kind === "year" ? "prev" : savedCompare;
  const range = periodRange(period);
  const query = `${periodQuery(period)}&scope=group`;
  const showYears = spansThirteenMonths(first, last);

  const cats = useReport(path, { ...range, compare });
  const fixed = useReport(path, { ...range, by: "fixed_flexible" });
  const months = useReport(path, { ...monthSpan(period), by: "month" });
  const years = useReport(path, { by: "year" }, showYears);
  const perMember = useReport(path, { ...range, by: "member_category" });
  const [membersOpen, setMembersOpen] = useState(false);

  const label = periodLabel(period);
  const total = cats.data?.total_cents ?? 0;
  const compareTotal = cats.data?.compare?.total_cents;
  const subtitle = cats.data ? heroSubtitle(period, today, compareTotal == null ? null : { name: compareName(period, compare), diff: total - compareTotal }, cats.data.per_month_cents) : "";
  const projection = cats.data?.projection_cents;

  const dayCard = dayRows.length > 0 && first && last && (
    <ChartCard key="days" title="By day" table={dayRows.map((r) => ({ key: r.key, label: r.key, cents: r.cents }))}>
      <p className="text-xs text-muted" data-testid="day-span">
        {daySpanText(first, last, days)} · {formatMoney(perDay ?? 0)} / day on average
      </p>
      <Columns cols={dayRows.map((r) => ({ key: r.key, label: String(Number(r.key.slice(8, 10))), cents: r.cents, current: tallest.includes(r.key), name: r.key }))} height={100} />
      {tallest.length > 0 && (
        <ul aria-label="Tallest days" className="text-sm">
          {tallest.map((key) => (
            <li key={key} className="flex justify-between gap-2 py-0.5" data-testid="tallest-day">
              <span>{shortDate(key)}</span>
              <b className="tabular-nums">{formatMoney(dayRows.find((r) => r.key === key)?.cents ?? 0)}</b>
            </li>
          ))}
        </ul>
      )}
    </ChartCard>
  );

  const monthCols = monthColumns(period).map((c) => ({ ...c, cents: months.data?.rows.find((r) => r.key === c.key)?.cents ?? 0, current: period.kind === "month" ? c.key === range.from.slice(0, 7) : c.key === today.slice(0, 7), name: c.key }));
  const monthCard = (
    <QueryState key="months" query={months} label="months">
      {() => (
        <ChartCard title={period.kind === "month" ? "Last 6 months" : "Month by month"} table={monthCols.map((c) => ({ key: c.key, label: c.key, cents: c.cents }))}>
          <Columns cols={monthCols} height={period.kind === "month" ? 100 : 120} />
        </ChartCard>
      )}
    </QueryState>
  );
  const whereCard = cats.data && (
    <ChartCard key="where" title="Where it went" table={cats.data.rows.filter((r) => r.cents > 0)}>
      <HBars bars={categoryBars(cats.data.rows, base, query, range)} total={total} />
    </ChartCard>
  );
  const fixedCard = (
    <QueryState key="fixed" query={fixed} label="fixed vs flexible">
      {(data) => {
        const [fixedCents, flexCents] = [data.rows.find((r) => r.key === "fixed")?.cents ?? 0, data.rows.find((r) => r.key === "flexible")?.cents ?? 0];
        return (
          <ChartCard title="Fixed vs flexible" table={data.rows}>
            <div className="flex h-3.5 gap-0.5" role="img" aria-label={`Fixed: ${formatMoney(fixedCents)}, Flexible: ${formatMoney(flexCents)}`}>
              {fixedCents > 0 && <span className="rounded-l-sm bg-primary" style={{ flexGrow: fixedCents }} />}
              {flexCents > 0 && <span className="rounded-r-sm bg-highlight" style={{ flexGrow: flexCents }} />}
            </div>
            <div className="flex justify-between gap-2 text-sm">
              <span>
                Fixed <b>{formatMoney(fixedCents)}</b>
              </span>
              <span>
                Flexible <b>{formatMoney(flexCents)}</b>
              </span>
            </div>
          </ChartCard>
        );
      }}
    </QueryState>
  );
  const changes = cats.data?.changes ?? [];
  const changesCard = (
    <section key="changes" aria-label="Biggest changes" className="rounded-card border border-line bg-card">
      <h2 className="px-4 pb-1.5 pt-3.5 font-heading text-md font-semibold">Biggest changes vs {period.kind === "year" ? "last year" : compareName(period, compare)}</h2>
      {cats.isSuccess && changes.length === 0 && <p className="border-t border-line-subtle px-4 py-2.5 text-sm text-muted">No changes.</p>}
      <ul>
        {changes.map((c) => (
          <li key={c.key} className="flex items-center gap-2.5 border-t border-line-subtle px-4 py-2.5 text-md" data-testid="change-row">
            <span className="min-w-0 flex-1 break-words">{c.label}</span>
            <b className="tabular-nums">{signedMoney(c.diff_cents ?? 0)}</b>
            <span className="min-w-11 text-right text-xs text-muted">{changePercent(c.diff_cents ?? 0, c.compare_cents ?? 0)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
  const yearCard = showYears && (
    <QueryState key="years" query={years} label="year over year">
      {(data) => (
        <ChartCard title="Year over year" table={data.rows.slice(-5)}>
          <Columns cols={data.rows.slice(-5).map((r) => ({ key: r.key, label: r.key, cents: r.cents, current: r.key === String(period.year) }))} height={100} values />
        </ChartCard>
      )}
    </QueryState>
  );
  const memberCard = (
    <QueryState key="members" query={perMember} label="who spent on what">
      {(data) => (
        <section aria-label="Who spent on what" className="rounded-card border border-line bg-card">
          <button type="button" aria-expanded={membersOpen} onClick={() => setMembersOpen(!membersOpen)} className="flex min-h-11 w-full items-center justify-between gap-2 px-4 py-3 font-heading text-md font-semibold">
            Who spent on what
            <span className={membersOpen ? "rotate-90" : ""} aria-hidden="true">
              <Icon name="chevronRight" size={18} />
            </span>
          </button>
          {membersOpen && (
            <ul data-testid="member-split">
              {data.rows.map((m) => (
                <li key={m.key} className="border-t border-line-subtle px-4 py-2.5">
                  <div className="flex justify-between gap-2 text-md font-medium">
                    <span className="min-w-0 break-words">{m.label}</span>
                    <b className="tabular-nums">{formatMoney(m.cents)}</b>
                  </div>
                  <ul className="text-sm text-muted">
                    {(m.rows ?? []).map((c) => (
                      <li key={c.key} className="flex justify-between gap-2">
                        <span className="min-w-0 break-words">{c.label}</span>
                        <span className="tabular-nums">{formatMoney(c.cents)}</span>
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </QueryState>
  );
  const onTrack = isCurrent(period, today) && projection != null && (
    <section key="track" aria-label="On track" className="flex flex-col gap-0.5 rounded-card border border-line bg-card px-4 py-3.5">
      <span className="text-md">
        <b>On track for ~{formatMoney(projection)}</b> {periodEndText(period)}
      </span>
      <span className="text-xs text-muted">{paceText(period, today)}</span>
    </section>
  );

  const cards = [onTrack, whereCard, fixedCard, changesCard, monthCard, yearCard, memberCard];

  return (
    <section className="space-y-3.5 px-5 pb-6" aria-label="Insights">
      <div className="flex items-center justify-between gap-3">
        <div className="flex min-w-0 flex-col">
          <h2 className="break-words font-heading text-xl font-semibold" data-testid="insights-title">
            {group.name}
          </h2>
          <span className="text-xs text-muted">
            This group · {sharesWord(group.is_solo)} · {group.currency}
          </span>
        </div>
        <div role="group" aria-label="Period" className={`${SEG_TRACK} w-[140px] shrink-0`}>
          {(["month", "year"] as const).map((k) => (
            <button key={k} type="button" aria-pressed={period.kind === k} className={segItem(period.kind === k)} onClick={() => setPeriod(currentPeriod(k, today))}>
              {k === "month" ? "Month" : "Year"}
            </button>
          ))}
        </div>
      </div>
      {dayCard}
      <div className="flex items-center justify-between">
        <button type="button" aria-label={period.kind === "month" ? "Previous month" : "Previous year"} className="flex size-11 items-center justify-center" onClick={() => setPeriod(shiftPeriod(period, -1))}>
          <Icon name="chevronLeft" size={20} />
        </button>
        <span className="text-md font-semibold" data-testid="period">
          {label}
        </span>
        <button
          type="button"
          aria-label={period.kind === "month" ? "Next month" : "Next year"}
          className="flex size-11 items-center justify-center disabled:text-muted disabled:opacity-50"
          disabled={isCurrentOrLater(period, today)}
          onClick={() => setPeriod(shiftPeriod(period, 1))}
        >
          <Icon name="chevronRight" size={20} />
        </button>
      </div>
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
      {cats.isSuccess && total === 0 && <p className="rounded-card border border-line bg-card p-4 text-md">Nothing spent in {label} yet.</p>}
      {cats.data && total > 0 && cards}
    </section>
  );
}
