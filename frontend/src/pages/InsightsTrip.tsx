import { Link, useOutletContext, useParams, useSearchParams } from "react-router-dom";

import { type GroupDetail } from "../api";
import { ChartCard, HBars } from "../components/charts";
import { UnknownPerson } from "../components/PersonFilter";
import { LoadFailure, QueryState } from "../components/ui";
import { periodRange, sharesWord } from "../lib/insights";
import { formatMoney } from "../lib/money";
import { lensListLink, lensParams, lensWord } from "../lib/people";
import { useHomeIsSolo } from "./budgetQueries";
import { DrillHeader, TopList } from "./InsightsCategory";
import { backQuery, useInsightsScope, usePeriod, useReport } from "./useInsightsData";

const ISO = /^\d{4}-\d{2}-\d{2}$/;

export default function InsightsTrip() {
  const group = useOutletContext<GroupDetail>();
  const homeIsSolo = useHomeIsSolo(group);
  const { trip = "" } = useParams();
  const [params] = useSearchParams();
  const [period] = usePeriod();
  const state = useInsightsScope(group, "home");
  const { lens, mainGroupId } = state;
  const who = lensParams(lens);
  const fallback = periodRange(period);
  const from = ISO.test(params.get("from") ?? "") ? (params.get("from") as string) : fallback.from;
  const to = ISO.test(params.get("to") ?? "") ? (params.get("to") as string) : fallback.to;
  const path = `/home/analytics/trip/${trip}/`;

  const cats = useReport(path, { from, to, by: "category", ...who }, !state.pending);
  const top = useReport(path, { from, to, by: "top_expenses", ...who }, !state.pending);
  const trips = useReport("/home/analytics/", { from, to, by: "trip", ...who }, !state.pending);
  const name = trips.data?.rows.find((r) => r.key === `trip:${trip}`)?.label ?? "Trip";
  const total = cats.data?.total_cents ?? 0;
  const span = from.slice(0, 4) === to.slice(0, 4) && from.endsWith("-01-01") && to.endsWith("-12-31") ? from.slice(0, 4) : `${from} – ${to}`;

  if (state.pending) return <p className="px-5 text-muted">Loading…</p>;
  if (state.mainFailed) return <LoadFailure className="mx-5" label="insights" error={state.mainFailed.error} retrying={state.mainFailed.isFetching} onRetry={() => void state.mainFailed?.refetch()} />;
  return (
    <section className="space-y-3.5 px-5 pb-6" aria-label={name}>
      <DrillHeader title={name} sub={`${span} · ${lensWord(lens) ?? sharesWord(homeIsSolo)} · ${cats.data?.currency ?? group.currency}`} back={`/g/${group.id}/insights?${backQuery(period, params)}`} />
      {state.unknown && <UnknownPerson />}
      <QueryState
        query={cats}
        label="this trip"
        empty={() => total === 0}
        emptyText={
          <>
            <p className="font-heading text-[40px] font-semibold leading-none tracking-[-1px] tabular-nums" data-testid="hero-total">
              {formatMoney(total)}
            </p>
            <p className="rounded-card border border-line bg-card p-4 text-md">Nothing spent on this trip in {span} yet.</p>
          </>
        }
      >
        {(data) => (
          <>
            <p className="font-heading text-[40px] font-semibold leading-none tracking-[-1px] tabular-nums" data-testid="hero-total">
              {formatMoney(total)}
            </p>
            {total > 0 && (
              // The trip's rows in Home's currency: the list total is this figure (063).
              <Link to={lensListLink(lens, { scope: "home", groupId: group.id, mainGroupId: mainGroupId ?? group.id, range: { from, to }, group: Number(trip) })} className="inline-flex min-h-11 items-center text-sm font-semibold text-primary">
                See expenses
              </Link>
            )}
            <ChartCard title="Categories" table={data.rows}>
              <HBars bars={data.rows.map((r) => ({ key: r.key, label: r.label, cents: r.cents }))} total={total} />
            </ChartCard>
            <QueryState query={top} label="biggest expenses">
              {(d) => <TopList title="Biggest on this trip" rows={d.rows} />}
            </QueryState>
          </>
        )}
      </QueryState>
    </section>
  );
}
