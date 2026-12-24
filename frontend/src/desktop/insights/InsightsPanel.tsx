// The desktop Insights drill-down (054): a SidePanel whose state is the URL's `panel` parameter,
// so Back closes it and a reload keeps it. Every panel ends in the matching expenses: the same
// list API the Expenses page reads, with a footer figure chosen so it equals the Insights figure
// it was opened from (docs/specs/054.md Proposal 4/5).
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { api, type GroupDetail, type GroupSummary } from "../../api";
import { QueryState } from "../../components/ui";
import { shortDate, type TripsMode } from "../../lib/insights";
import { apiParams, toSearch, type Filters } from "../../lib/expenseFilters";
import { formatMoney } from "../../lib/money";
import { EVERYONE, lensActive, lensFilters, lensParams, lensWord, lineGroup, type Lens } from "../../lib/people";
import { fetchExpensePage, nextExpensePage, type AnyRow } from "../../pages/useExpenseList";
import { useReport, type ReportRow } from "../../pages/useInsightsData";
import DataTable, { type Column } from "../ui/DataTable";
import SidePanel from "../ui/SidePanel";
import { RankedBars, type Mark } from "./charts";

// ---- the panel in the URL -------------------------------------------------------------------

export type PanelKey =
  | { kind: "category"; id: string; child: string | null; trips: TripsMode }
  | { kind: "trip"; id: string; from: string; to: string }
  | { kind: "day"; day: string }
  | { kind: "fixed" };

const DAY = /^\d{4}-\d{2}-\d{2}$/;
const ID = /^\d+$/;

export function parsePanel(raw: string | null): PanelKey | null {
  if (!raw) return null;
  const [kind, ...rest] = raw.split(":");
  if (kind === "fixed" && rest[0] === undefined) return { kind };
  if (kind === "day" && DAY.test(rest[0] ?? "")) return { kind, day: rest[0] };
  if (kind === "category" && ID.test(rest[0] ?? "")) {
    const child = ID.test(rest[1] ?? "") ? rest[1] : null;
    return { kind, id: rest[0], child, trips: rest[2] === "spread" ? "spread" : "lines" };
  }
  if (kind === "trip" && ID.test(rest[0] ?? "") && DAY.test(rest[1] ?? "") && DAY.test(rest[2] ?? "")) return { kind, id: rest[0], from: rest[1], to: rest[2] };
  return null;
}

export function panelParam(p: PanelKey): string {
  switch (p.kind) {
    case "fixed":
      return "fixed";
    case "day":
      return `day:${p.day}`;
    case "category":
      return `category:${p.id}:${p.child ?? ""}:${p.trips}`;
    case "trip":
      return `trip:${p.id}:${p.from}:${p.to}`;
  }
}

// ---- which list, and which of its figures equals the Insights figure ------------------------

export type Scope = "group" | "home";
export type ListSpec = {
  /** The list API path. */
  url: string;
  filters: Filters;
  /** `total`: every member's amount (a group's Insights counts every member's owed share, whose
   *  sum is the amount). `our_share`: the household's owed share (032), Home's figure. The rest
   *  are the person's (or household's) share or payments (063). */
  figure: "total" | "our_share" | "share_of" | "payer" | "our_paid";
  /** The Expenses page with exactly this filter. */
  open: string;
  /** Rows carry `group_name` (Home lists). */
  home: boolean;
};

const page = (groupId: number, f: Filters) => `/g/${groupId}/expenses?${toSearch(f).toString()}`;

/** One person's figure, or Paid (063): the list filtered by the same person and measure. */
export function lensList(scope: Scope, group: GroupDetail, mainGroupId: number, f: Filters, lens: Lens, only?: number): ListSpec {
  const range = { from: f.from ?? "", to: f.to ?? "" };
  const filters = lensFilters(lens, { scope, groupId: group.id, mainGroupId, range, group: only, extra: f });
  const home = scope === "home";
  const figure = lens.person ? (lens.measure === "paid" ? "payer" : "share_of") : home ? "our_paid" : "total";
  return { url: home ? "/home/expenses/" : `/groups/${group.id}/expenses/`, filters, figure, open: page(home ? mainGroupId : group.id, filters), home };
}

const FIGURES = { total: "total_cents", our_share: "our_share_cents", share_of: "share_of_cents", payer: "payer_cents", our_paid: "our_paid_cents" } as const;

/** The list for a panel (docs/specs/054.md): group → the group's list, total; Home with trips as
 *  lines → the main group's list, our share; Home spread (and Fixed, which `trips` never changes)
 *  → `home/expenses/`, our share. */
export function panelList(scope: Scope, group: GroupDetail, mainGroupId: number, f: Filters, trips: TripsMode, lens: Lens = EVERYONE): ListSpec {
  if (lensActive(lens)) return lensList(scope, group, mainGroupId, f, lens, lineGroup(scope, trips, mainGroupId));
  if (scope === "group") return { url: `/groups/${group.id}/expenses/`, filters: f, figure: "total", open: page(group.id, f), home: false };
  if (trips === "lines") return { url: `/groups/${mainGroupId}/expenses/`, filters: f, figure: "our_share", open: page(mainGroupId, f), home: false };
  return { url: "/home/expenses/", filters: f, figure: "our_share", open: page(mainGroupId, { ...f, home: true }), home: true };
}

// ---- the expenses table ---------------------------------------------------------------------

function apiQuery(f: Filters): string {
  const p = apiParams(f);
  return p.toString();
}

export function PanelExpenses({ spec, figureLabel, currencyNote }: { spec: ListSpec; figureLabel: (count: number) => string; currencyNote?: string }) {
  const query = apiQuery(spec.filters);
  const list = useInfiniteQuery({
    queryKey: ["expenses", "insights-panel", spec.url, query],
    queryFn: ({ pageParam }) => fetchExpensePage(spec.url, query, pageParam),
    initialPageParam: 1,
    getNextPageParam: nextExpensePage,
  });
  const pages = list.data?.pages ?? [];
  const rows = pages.flatMap((p) => p.results);
  const summary = pages[0]?.summary;
  const columns: Column<AnyRow>[] = [
    { id: "date", header: "Date", width: "6.5rem", cell: (r) => <span className="whitespace-nowrap tabular-nums">{shortDate(r.date)}</span> },
    { id: "description", header: "Description", cell: (r) => <span className="break-words">{r.description}</span> },
    ...(spec.home ? [{ id: "group", header: "Group", width: "7rem", cell: (r: AnyRow) => <span className="break-words text-muted">{r.group_name}</span> }] : []),
    { id: "amount", header: "Amount", align: "end", width: "7rem", cell: (r) => <span className="tabular-nums">{formatMoney(r.home_amount_cents ?? r.amount_cents)}</span> },
  ];
  const figure = summary?.[FIGURES[spec.figure]] ?? 0;
  const footer = summary && rows.length > 0 && (
    <tr className="border-t border-line font-semibold">
      <td colSpan={columns.length - 1} className="px-3 py-2" data-testid="panel-footer-label">
        {figureLabel(summary.count)}
        {currencyNote && <span className="font-normal text-muted"> {currencyNote}</span>}
      </td>
      <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums" data-testid="panel-footer">
        {formatMoney(figure)}
      </td>
    </tr>
  );
  return (
    <div className="space-y-2">
      <DataTable
        label="Expenses"
        rows={rows}
        rowKey={(r) => r.id}
        columns={columns}
        loading={list.isPending}
        error={list.isError ? list.error : undefined}
        onRetry={() => void list.refetch()}
        emptyText="No expenses here."
        hasMore={list.hasNextPage}
        onLoadMore={() => void list.fetchNextPage()}
        loadingMore={list.isFetchingNextPage}
        footer={footer || undefined}
      />
      <Link to={spec.open} className="inline-flex min-h-10 items-center text-sm font-semibold text-primary">
        Open in Expenses
      </Link>
    </div>
  );
}

function Figure({ label, cents, currency }: { label: string; cents: number; currency: string }) {
  return (
    <p className="flex items-baseline justify-between gap-2 text-sm">
      <span className="text-muted">{label}</span>
      <b className="font-heading text-xl tabular-nums" data-testid="panel-figure">
        {formatMoney(cents)} <span className="text-sm font-normal text-muted">{currency}</span>
      </b>
    </p>
  );
}

// ---- the panels -----------------------------------------------------------------------------

export type PanelContext = {
  scope: Scope;
  group: GroupDetail;
  mainGroupId: number;
  path: string;
  range: { from: string; to: string };
  rangeLabel: string;
  currency: string;
  fixedCents: number;
  dayRows: ReportRow[];
  lens: Lens;
};

const plural = (n: number) => `${n} ${n === 1 ? "expense" : "expenses"}`;
const figureText = (spec: ListSpec, lens: Lens) => (count: number) => {
  if (spec.figure === "total") return `All ${plural(count)}`;
  if (spec.figure === "our_share") return `Our share of ${plural(count)}`;
  if (!lens.person) return `We paid in ${plural(count)}`;
  return lens.measure === "paid" ? `${lens.person.label} paid in ${plural(count)}` : `${lens.person.label}’s share of ${plural(count)}`;
};

function CategoryPanel({ ctx, panel, onNarrow }: { ctx: PanelContext; panel: Extract<PanelKey, { kind: "category" }>; onNarrow: (child: string | null) => void }) {
  const trips = ctx.scope === "home" ? panel.trips : "lines";
  const extra: Record<string, string> = { ...(ctx.scope === "home" ? { trips } : {}), ...lensParams(ctx.lens) };
  const subs = useReport(ctx.path, { ...ctx.range, ...extra, level: "2", category: panel.id });
  const parent = useReport(ctx.path, { ...ctx.range, ...extra });
  const name = parent.data?.rows.find((r) => r.key === panel.id)?.label ?? "Category";
  const spec = panelList(ctx.scope, ctx.group, ctx.mainGroupId, { category: Number(panel.child ?? panel.id), ...ctx.range }, trips, ctx.lens);
  return (
    <QueryState query={subs} label="this category">
      {(d) => {
        const child = panel.child ? d.rows.find((r) => r.key === panel.child) : undefined;
        const marks: Mark[] = d.rows.filter((r) => r.cents > 0).map((r) => ({ key: r.key, label: r.label, name: r.label, cents: r.cents }));
        return (
          <div className="space-y-4" data-testid="category-panel" data-name={name}>
            <p className="text-sm text-muted">
              {ctx.rangeLabel}
              {ctx.scope === "home" && ` · trips ${trips === "spread" ? "spread" : "as their own line"}`}
            </p>
            <Figure label={child ? child.label : `${name} in Insights`} cents={child ? child.cents : (d.total_cents ?? 0)} currency={ctx.currency} />
            <section aria-label="Sub-categories" className="space-y-2">
              <h3 className="font-heading text-md font-semibold">Sub-categories</h3>
              <RankedBars label="Sub-categories" marks={marks} total={d.total_cents ?? 0} onOpen={(m) => onNarrow(m.key === panel.child || !ID.test(m.key) ? null : m.key)} />
              {panel.child && (
                <button type="button" className="text-sm font-semibold text-primary" onClick={() => onNarrow(null)}>
                  Show all of {name}
                </button>
              )}
            </section>
            <PanelExpenses spec={spec} figureLabel={figureText(spec, ctx.lens)} />
          </div>
        );
      }}
    </QueryState>
  );
}

function FixedPanel({ ctx }: { ctx: PanelContext }) {
  // `trips` never changes `fixed_flexible`, so Home always reads home/expenses/ (both modes).
  const spec = panelList(ctx.scope, ctx.group, ctx.mainGroupId, { source: "recurring", ...ctx.range }, "spread", ctx.lens);
  return (
    <div className="space-y-4" data-testid="fixed-panel">
      <p className="text-sm text-muted">{ctx.rangeLabel} · expenses created by recurring rules</p>
      <Figure label="Fixed in Insights" cents={ctx.fixedCents} currency={ctx.currency} />
      <PanelExpenses spec={spec} figureLabel={figureText(spec, ctx.lens)} />
    </div>
  );
}

function DayPanel({ ctx, day }: { ctx: PanelContext; day: string }) {
  const cents = ctx.dayRows.find((r) => r.key === day)?.cents ?? 0;
  const spec = panelList("group", ctx.group, ctx.mainGroupId, { from: day, to: day }, "lines", ctx.lens);
  return (
    <div className="space-y-4" data-testid="day-panel">
      <Figure label={`${shortDate(day)} in Insights`} cents={cents} currency={ctx.currency} />
      <PanelExpenses spec={spec} figureLabel={figureText(spec, ctx.lens)} />
    </div>
  );
}

function TripPanel({ ctx, panel }: { ctx: PanelContext; panel: Extract<PanelKey, { kind: "trip" }> }) {
  const path = `/home/analytics/trip/${panel.id}/`;
  const range = { from: panel.from, to: panel.to };
  const cats = useReport(path, { ...range, by: "category", ...lensParams(ctx.lens) });
  const top = useReport(path, { ...range, by: "top_expenses", ...lensParams(ctx.lens) });
  const groups = useQuery({ queryKey: ["groups"], queryFn: () => api<GroupSummary[]>("GET", "/groups/") });
  const trip = groups.data?.find((g) => String(g.id) === panel.id);
  const tripId = Number(panel.id);
  // For a person the trip's rows come in Home's currency, so the footer is the figure (063).
  const active = lensActive(ctx.lens);
  const spec: ListSpec = active ? lensList("home", ctx.group, ctx.mainGroupId, range, ctx.lens, tripId) : { url: `/groups/${tripId}/expenses/`, filters: range, figure: "our_share", open: page(tripId, range), home: false };
  return (
    <QueryState query={cats} also={[groups]} label="this trip">
      {(d) => {
        const foreign = !active && trip != null && trip.currency !== ctx.currency;
        const marks: Mark[] = d.rows.filter((r) => r.cents > 0).map((r) => ({ key: r.key, label: r.label, name: r.label, cents: r.cents }));
        return (
          <div className="space-y-4" data-testid="trip-panel">
            <p className="text-sm text-muted">
              {trip?.name ?? "Trip"} · {shortDate(panel.from)} {panel.from.slice(0, 4)} – {shortDate(panel.to)} {panel.to.slice(0, 4)}
            </p>
            <Figure label={active ? `${lensWord(ctx.lens)} in Insights` : "Our share in Insights"} cents={d.total_cents ?? 0} currency={ctx.currency} />
            <RankedBars label="Categories" marks={marks} total={d.total_cents ?? 0} />
            <QueryState query={top} label="biggest expenses">
              {(t) => (
                <section aria-label="Biggest expenses" className="space-y-1 text-sm">
                  <h3 className="font-heading text-md font-semibold">Biggest expenses</h3>
                  {t.rows.map((r) => (
                    <p key={r.key} className="flex justify-between gap-2">
                      <span className="min-w-0 break-words">
                        {r.label} <span className="text-muted">· {shortDate(r.date ?? "")}</span>
                      </span>
                      <b className="tabular-nums">{formatMoney(r.cents)}</b>
                    </p>
                  ))}
                </section>
              )}
            </QueryState>
            <PanelExpenses
              spec={spec}
              figureLabel={(n) => active ? figureText(spec, ctx.lens)(n) : `Our share of ${plural(n)} in ${trip?.currency ?? ""}`}
              currencyNote={foreign ? `before conversion; ${formatMoney(d.total_cents ?? 0)} ${ctx.currency} in Insights` : undefined}
            />
          </div>
        );
      }}
    </QueryState>
  );
}

const TITLES: Record<PanelKey["kind"], string> = { category: "Category", trip: "Trip", day: "Day", fixed: "Fixed" };

export default function InsightsPanel({ ctx, panel, onClose, onChange }: { ctx: PanelContext; panel: PanelKey; onClose: () => void; onChange: (p: PanelKey) => void }) {
  return (
    <SidePanel title={TITLES[panel.kind]} onClose={onClose}>
      {panel.kind === "category" && <CategoryPanel ctx={ctx} panel={panel} onNarrow={(child) => onChange({ ...panel, child })} />}
      {panel.kind === "fixed" && <FixedPanel ctx={ctx} />}
      {panel.kind === "day" && <DayPanel ctx={ctx} day={panel.day} />}
      {panel.kind === "trip" && <TripPanel ctx={ctx} panel={panel} />}
    </SidePanel>
  );
}
