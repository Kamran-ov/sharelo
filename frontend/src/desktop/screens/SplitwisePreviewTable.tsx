// The desktop preview of both Splitwise imports (053 §4): every row of the preview's `table` in a
// DataTable with one column per person, status filter chips, and the balance panel beside it.
// Nothing here builds a request; the rows come straight from the server's preview.
import { useMemo, useState, type ReactNode } from "react";

import type { Schemas } from "../../api";
import { Chip } from "../../components/ui";
import { formatMoney } from "../../lib/money";
import DataTable, { type Column } from "../ui/DataTable";

export type TableRow = Schemas["SplitwiseTableRow"];
export type StatusFilter = "all" | "shared" | "personal" | "payment" | "converted" | "skipped";

const FILTERS: { id: StatusFilter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "shared", label: "Shared" },
  { id: "personal", label: "Personal" },
  { id: "payment", label: "Payment" },
  { id: "converted", label: "Converted" },
  { id: "skipped", label: "Skipped" },
];

const SKIP_TEXT: Record<string, string> = {
  existing: "already imported",
  zero_cost: "no amount",
  no_effect: "no effect on anyone",
  personal_skipped: "skipped by you",
  unassigned: "choose who paid",
  deleted: "deleted in Splitwise",
};

const STATUS_LABEL: Record<TableRow["status"], string> = { shared: "Shared", personal: "Personal", payment: "Payment", skipped: "Skipped" };

export function statusText(r: TableRow): string {
  if (r.status !== "skipped") return STATUS_LABEL[r.status];
  return r.skip_reason ? `Skipped · ${SKIP_TEXT[r.skip_reason] ?? r.skip_reason}` : "Skipped";
}

export function matchesFilter(r: TableRow, f: StatusFilter): boolean {
  if (f === "all") return true;
  if (f === "converted") return r.converted;
  return r.status === f;
}

/** Every name that owes in some row, in order of first appearance (the server lists them by member). */
export function personColumns(rows: TableRow[]): string[] {
  const names: string[] = [];
  for (const r of rows) for (const s of r.shares) if (!names.includes(s.name)) names.push(s.name);
  return names;
}

export function PreviewTable({ rows, groupCurrency }: { rows: TableRow[]; groupCurrency: string }) {
  const [filter, setFilter] = useState<StatusFilter>("all");
  const names = useMemo(() => personColumns(rows), [rows]);
  const shown = useMemo(() => rows.filter((r) => matchesFilter(r, filter)), [rows, filter]);
  const counts = useMemo(() => Object.fromEntries(FILTERS.map((f) => [f.id, rows.filter((r) => matchesFilter(r, f.id)).length])), [rows]);

  const columns = useMemo<Column<TableRow>[]>(
    () => [
      { id: "date", header: "Date", cell: (r) => <span className="whitespace-nowrap tabular-nums">{r.date ?? ""}</span>, sortValue: (r) => r.date ?? "", width: "7.5rem" },
      { id: "description", header: "Description", cell: (r) => <span className="break-words">{r.description}</span>, sortValue: (r) => r.description },
      { id: "category", header: "Category", cell: (r) => r.category, sortValue: (r) => r.category },
      {
        id: "amount",
        header: "Amount",
        align: "end",
        cell: (r) => formatMoney(r.converted && r.original_amount_cents !== null ? r.original_amount_cents : r.amount_cents),
        sortValue: (r) => (r.converted && r.original_amount_cents !== null ? r.original_amount_cents : r.amount_cents),
      },
      { id: "currency", header: "Currency", cell: (r) => (r.converted && r.original_currency ? r.original_currency : r.currency), width: "5.5rem" },
      {
        id: "converted",
        header: `Converted (${groupCurrency})`,
        align: "end",
        cell: (r) => (r.converted ? formatMoney(r.amount_cents) : ""),
        sortValue: (r) => (r.converted ? r.amount_cents : 0),
      },
      ...names.map<Column<TableRow>>((name) => ({
        id: `person:${name}`,
        header: name,
        align: "end",
        cell: (r) => {
          const s = r.shares.find((x) => x.name === name);
          return s ? formatMoney(s.cents) : "";
        },
        sortValue: (r) => r.shares.find((x) => x.name === name)?.cents ?? 0,
      })),
      {
        id: "status",
        header: "Status",
        cell: (r) => (
          <span className="inline-flex flex-wrap items-center gap-1.5">
            <span className={r.status === "skipped" ? "text-muted" : ""}>{statusText(r)}</span>
            {r.converted && <span className="rounded-pill border border-line px-2 text-xs text-muted">Converted</span>}
          </span>
        ),
        sortValue: (r) => statusText(r),
      },
    ],
    [names, groupCurrency],
  );

  return (
    <div className="flex min-w-0 flex-col gap-3">
      <div role="group" aria-label="Show rows" className="flex flex-wrap gap-2">
        {FILTERS.map((f) => (
          <Chip key={f.id} selected={filter === f.id} onClick={() => setFilter(f.id)}>
            {f.label} <span className="tabular-nums text-muted">{counts[f.id]}</span>
          </Chip>
        ))}
      </div>
      <DataTable
        label="Preview rows"
        rows={shown}
        rowKey={(r) => r.ref}
        columns={columns}
        rowLabel={(r) => `${r.date ?? ""} ${r.description}`}
        emptyText={filter === "all" ? "This preview has no rows." : "No rows with this status."}
      />
    </div>
  );
}

/** The preview layout: the table on the left, the balance panel beside it on the right. */
export function PreviewLayout({ table, panel }: { table: ReactNode; panel: ReactNode }) {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)_var(--panel-width)] items-start gap-6" data-testid="sw-preview-layout">
      <div className="min-w-0">{table}</div>
      <aside aria-label="Balance check" className="sticky top-(--topbar-height) flex max-h-[calc(100vh-var(--topbar-height))] flex-col rounded-card border border-line bg-card" data-testid="sw-balance-panel">
        {panel}
      </aside>
    </div>
  );
}

/** Panel body scrolls; the actions (refusals + Import) stay at the bottom, always visible. */
export function PanelBody({ children, actions }: { children: ReactNode; actions: ReactNode }) {
  return (
    <>
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4">{children}</div>
      <div className="sticky bottom-0 space-y-2 border-t border-line bg-card p-4" data-testid="sw-panel-actions">
        {actions}
      </div>
    </>
  );
}
