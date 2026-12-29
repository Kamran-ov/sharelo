import { useQuery } from "@tanstack/react-query";
import { splitGroup } from "../../lib/sharing";
import { useMemo, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";

import { api, type CategoryDefaults, type CategoryNode, type ExpenseRow, type GroupDetail } from "../../api";
import { useServerZone } from "../../auth";
import { Button, ErrorText, LoadFailure, LoadingBlock } from "../../components/ui";
import { dateInZone, localToday } from "../../lib/dates";
import { buildPatchBody, type FormValues } from "../../lib/expenseBody";
import ExportButton from "../../components/ExportButton";
import { chips, exportLine, listPeople, personFigures, withoutChip } from "../../lib/expenseFilters";
import { SOURCE_LABELS, SPLIT_LABELS, shareText } from "../../lib/expenseRows";
import { highlightParts } from "../../lib/highlight";
import { allowedSort, type ExpenseSort } from "../../lib/expenseSort";
import { inlineBlock, splitChoices, whoOfRow, type InlineField, type PanelField } from "../../lib/inlineEdit";
import { otherOf, type Who } from "../../lib/presets";
import { centsToInput, formatMoney } from "../../lib/money";
import { editValues, type SheetSubmit } from "../../pages/expenseForm";
import { useGroup } from "../../pages/GroupShell";
import { errorText, useExpenseActions } from "../../pages/useExpenseActions";
import { LastKnown } from "../../components/Offline";
import { TripCard } from "../../components/TripCard";
import { WaitingBlock } from "../../components/Waiting";
import { useExpenseList, type AnyRow } from "../../pages/useExpenseList";
import { useAddAgain } from "../addAgain";
import ExpensePanel from "../ExpensePanel";
import CategoryCombo from "../ui/CategoryCombo";
import { categoryStyle, labelMap } from "../../lib/categories";
import Icon from "../../components/Icon";
import { ReceiptMark } from "../../components/Receipts";
import DataTable, { type Column, type Sort } from "../ui/DataTable";
import Dialog from "../ui/Dialog";
import { CellRefusal } from "../ui/EditableCell";
import FilterBar from "../ui/FilterBar";
import SidePanel from "../ui/SidePanel";

const count = (n: number) => n.toLocaleString("en-US");

/** 055: the search words marked in a description (`lib/highlight.ts`; display only). */
function Highlighted({ text, q }: { text: string; q: string | undefined }) {
  return (
    <>
      {highlightParts(text, q).map((p, i) =>
        p.match ? (
          <mark key={i} className="rounded-sm bg-highlight-soft text-ink">
            {p.text}
          </mark>
        ) : (
          p.text
        ),
      )}
    </>
  );
}

/** `-amount` ↔ { id: "amount", dir: "desc" }. */
function toSort(s: ExpenseSort): Sort {
  return { id: s.replace("-", ""), dir: s.startsWith("-") ? "desc" : "asc" };
}

/** A new column starts descending (newest, largest first); the same column flips. */
function nextServerSort(current: Sort, picked: Sort | null): ExpenseSort {
  const next: Sort = picked === null ? { id: current.id, dir: "asc" } : picked.id !== current.id ? { id: picked.id, dir: "desc" } : picked;
  return `${next.dir === "desc" ? "-" : ""}${next.id}` as ExpenseSort;
}

/** The filters (032) the bar has no field for, shown as removable chips: the URL-only ones and,
 *  since 059, the top-bar search text `q`. */
const URL_ONLY_CHIPS = new Set(["q", "merchant", "source", "our_paid", "group"]);

/** 057: the Notes cell shows the first line; the full note is in the tooltip. */
function NotePreview({ notes }: { notes: string }) {
  if (!notes) return <span className="text-muted">—</span>;
  const [first, ...rest] = notes.split("\n");
  return (
    <span className="block truncate text-left" title={notes}>
      {first}
      {rest.length > 0 ? " …" : ""}
    </span>
  );
}

/**
 * Desktop expenses (053 §1): one server-sorted, server-paged table over the same list read as
 * the phone page (`useExpenseList`), group or Home scope. Inline edits and the panel send the
 * phone's PATCH body (`buildPatchBody`); the bulk bar is group scope only.
 */
export default function DesktopExpenses() {
  const group = useOutletContext<GroupDetail>();
  const L = useExpenseList(group);
  const { list, tree, home, rows, summary, currency, filters, setFilters } = L;
  const defaults = useQuery({ queryKey: ["defaults", group.id], queryFn: () => api<CategoryDefaults>("GET", `/groups/${group.id}/category-defaults/`) });
  const actions = useExpenseActions(group, defaults.data);
  const [opened, setOpened] = useState<{ row: AnyRow; focus?: PanelField } | null>(null);
  const me = group.my_member_id;

  const categoryLabel = useMemo(() => labelMap(tree.data ?? []), [tree.data]);
  const foreignOf = (r: AnyRow) => r.original_currency != null && r.original_currency !== group.currency;

  /** One inline change through the phone's PATCH body: the form's values with one field changed. */
  const saveField = async (r: AnyRow, change: Partial<FormValues>) => {
    const initial = editValues(group, r);
    await actions.patch(r.id, buildPatchBody({ ...initial, ...change }, initial, splitGroup(group, r)));
    await actions.refresh();
  };

  const ownRow = (r: AnyRow) => r.group_id === undefined || r.group_id === group.id;
  const editable = !home;
  /** 076: a stored expense keeps its people, also those whose access ended since. */
  const peopleIds = (r: AnyRow) => splitGroup(group, r).members.map((m) => m.id);

  /** 057: the form's reading of a row, and what an inline edit of `field` may do with it. */
  const formOf = (r: AnyRow) => editValues(group, r);
  const verdict = (r: AnyRow, field: InlineField) =>
    inlineBlock(field, { split_type: r.split_type, payerCount: r.payers.length, foreign: foreignOf(r), who: formOf(r).who }, group);
  /** A cell that cannot edit in place opens the panel at its field instead. */
  const toPanel = (field: InlineField) => (r: AnyRow) => {
    const v = verdict(r, field);
    if (v.kind !== "panel") return false;
    setOpened({ row: r, focus: v.focus });
    return true;
  };
  const sortable = (id: string) => (allowedSort(id as ExpenseSort, home) ? () => 0 : undefined);
  const PANEL = "__panel";

  const columns: Column<AnyRow>[] = [
    {
      id: "date",
      header: "Date",
      width: "8.5rem",
      sortValue: sortable("date"),
      cell: (r) => <span className="tabular-nums">{r.date}</span>,
      edit: editable ? { kind: "date", value: (r) => r.date, label: (r) => `Date of ${r.description}`, save: (r, v) => saveField(r, { date: String(v) }) } : undefined,
    },
    {
      id: "description",
      header: "Description",
      sortValue: sortable("description"),
      cell: (r) => (
        <span className="flex min-w-0 flex-col text-left">
          <span className="break-words" data-testid="expense-description">
            <Highlighted text={r.description} q={filters.q} />
          </span>
          <ReceiptMark row={r} />
          {home && r.group_name && <span className="text-xs text-muted">{r.group_name}</span>}
        </span>
      ),
      edit: editable ? { kind: "text", value: (r) => r.description, label: (r) => `Description of ${r.description}`, save: (r, v) => saveField(r, { description: String(v) }) } : undefined,
    },
    {
      id: "category",
      header: "Category",
      sortValue: sortable("category"),
      cell: (r) => {
        // 058: the category's own tile (icon + colour), the same rule as the phone row.
        const style = categoryStyle(tree.data ?? [], r.category);
        return (
          <span className="inline-flex min-w-0 items-center gap-2 text-left" data-testid="category-chip">
            <span className={`flex size-6 shrink-0 items-center justify-center rounded-sm ${style.tile ? `${style.tile} text-ink` : "bg-highlight-soft text-primary"}`} aria-hidden>
              <Icon name={style.icon} size={14} />
            </span>
            <span className="break-words">{categoryLabel.get(r.category) ?? ""}</span>
          </span>
        );
      },
      edit: editable ? { kind: "category", value: (r) => r.category, label: (r) => `Category of ${r.description}`, save: (r, v) => saveField(r, { category: Number(v) }) } : undefined,
    },
    {
      id: "payer",
      header: "Paid by",
      sortValue: sortable("payer"),
      cell: (r) => (!ownRow(r) ? "" : r.payers.length > 1 ? "Several people" : r.payers[0]?.member === me ? "You" : L.memberName(r.payers[0]?.member)),
      edit:
        editable && !group.is_solo
          ? {
              kind: "select",
              value: (r) => String(r.payers[0]?.member ?? ""),
              options: (r) => splitGroup(group, r).members.map((m) => ({ value: String(m.id), label: m.id === me ? `${m.display_name} (you)` : m.display_name })),
              label: (r) => `Paid by of ${r.description}`,
              intercept: toPanel("payer"),
              save: (r, v) => saveField(r, { payerId: Number(v) }),
            }
          : undefined,
    },
    {
      id: "amount",
      header: `Amount (${currency})`,
      align: "end",
      width: "9rem",
      sortValue: sortable("amount"),
      cell: (r) => (
        <span className="flex flex-col items-end">
          <span>{formatMoney(home ? (r.home_amount_cents ?? r.amount_cents) : r.amount_cents)}</span>
          {home && r.currency !== currency && (
            <span className="text-xs text-muted">
              {formatMoney(r.amount_cents)} {r.currency}
            </span>
          )}
          {!home && foreignOf(r) && r.original_amount_cents != null && (
            <span className="text-xs text-muted">
              {formatMoney(r.original_amount_cents)} {r.original_currency}
            </span>
          )}
        </span>
      ),
      edit: editable
        ? {
            kind: "amount",
            value: (r) => r.amount_cents,
            label: (r) => `Amount of ${r.description}`,
            save: async (r, v) => {
              const check = verdict(r, "amount");
              if (check.kind === "refuse") throw new CellRefusal(check.reason);
              await saveField(r, { amountText: centsToInput(Number(v)) }); // money-input: the form's amount field
            },
          }
        : undefined,
    },
    { id: "share", header: "My share", sortValue: sortable("share"), cell: (r) => (ownRow(r) ? shareText(r, me) : "") },
    {
      id: "split",
      header: "Split",
      sortValue: sortable("split"),
      cell: (r) => SPLIT_LABELS[r.split_type] ?? r.split_type,
      edit:
        editable && !group.is_solo
          ? {
              kind: "select",
              value: (r) => whoOfRow(formOf(r).who),
              options: (r) => [
                ...splitChoices(peopleIds(r).length, L.memberName(otherOf(r.payers[0]?.member ?? me ?? 0, peopleIds(r)))).map((c) => ({ value: c.who, label: c.label })),
                { value: PANEL, label: "Custom… (opens the panel)" },
              ],
              label: (r) => `Split of ${r.description}`,
              intercept: toPanel("split"),
              save: async (r, v) => {
                if (v === PANEL) {
                  setOpened({ row: r, focus: "split" });
                  return;
                }
                await saveField(r, { who: v as Who, mode: "none" });
              },
            }
          : undefined,
    },
    { id: "source", header: "Source", sortValue: sortable("source"), cell: (r) => SOURCE_LABELS[r.source ?? "manual"] ?? r.source },
    {
      id: "notes",
      header: "Notes",
      width: "10rem",
      cell: (r) => <NotePreview notes={r.notes ?? ""} />,
      edit: editable
        ? {
            kind: "multiline",
            value: (r) => r.notes ?? "",
            label: (r) => `Notes of ${r.description}`,
            save: async (r, v) => {
              await actions.patch(r.id, { notes: String(v) });
              await actions.refresh();
            },
          }
        : undefined,
    },
  ];

  const sort = toSort(L.sort);
  const selectable = !home;
  const lead = 4 + (selectable ? 1 : 0);
  const total = summary?.count ?? 0;
  const footer = summary && rows.length > 0 && (
    <>
      <tr className="h-(--table-row-height)">
        <td colSpan={lead} className="px-3" data-testid="footer-count">
          All {count(total)} filtered
          {list.hasNextPage ? <span className="font-normal text-muted"> · {count(rows.length)} of {count(L.count ?? total)} loaded</span> : null}
        </td>
        <td className="whitespace-nowrap px-3 text-right tabular-nums" data-testid="footer-total">
          Total {formatMoney(summary.total_cents)} {currency}
        </td>
        <td colSpan={4} />
      </tr>
      {personFigures(summary, filters, L.personName).map((p) => (
        <tr key={p.key} className="h-(--table-row-height)">
          <td colSpan={lead} className="px-3">
            {p.label} (of all filtered)
          </td>
          <td className="whitespace-nowrap px-3 text-right tabular-nums" data-testid={`footer-${p.key}`}>
            {p.label} {formatMoney(p.cents)} {currency}
          </td>
          <td colSpan={4} />
        </tr>
      ))}
      <tr className="h-(--table-row-height)">
        <td colSpan={lead} className="px-3 font-normal text-muted">
          {group.is_solo ? "My spending" : "Our share"} (the household’s share of all filtered)
        </td>
        <td className="whitespace-nowrap px-3 text-right tabular-nums" data-testid="footer-our-share">
          {group.is_solo ? "My spending" : "Our share"} {formatMoney(summary.our_share_cents)} {currency}
        </td>
        <td colSpan={4} />
      </tr>
    </>
  );

  const urlChips = chips(filters, { category: () => undefined, payer: L.personName, group: (id) => rows.find((r) => r.group_id === id)?.group_name }, localToday()).filter((c) => URL_ONLY_CHIPS.has(c.key));

  return (
    <section data-desktop-screen="expenses" className="flex flex-col gap-4 pb-6" aria-label="Expenses">
      <header className="flex items-baseline justify-between gap-3">
        <h1 className="font-heading text-xl font-semibold">{home ? "Expenses with linked trips" : "Expenses"}</h1>
        <ExportButton source={L.source} what={summary ? exportLine(summary, currency) : ""} disabled={!summary?.count} payments={!group.is_solo} />
      </header>
      <div className="max-w-4xl empty:hidden">
        <TripCard group={group} />
      </div>
      <LastKnown groupId={group.id} reads={[`${L.source.route}?`]} />
      <WaitingBlock groupId={group.id} />
      {tree.isError ? (
        <LoadFailure label="categories" error={tree.error} retrying={tree.isFetching} onRetry={() => void tree.refetch()} />
      ) : tree.isPending ? (
        <LoadingBlock label="filters" />
      ) : (
        <FilterBar
          value={filters}
          onChange={setFilters}
          tree={tree.data}
          members={listPeople(group.members, home)}
          amount={{ currency, boundMin: summary?.amount_min_cents, boundMax: summary?.amount_max_cents }}
        />
      )}
      {urlChips.length > 0 && (
        <ul className="flex flex-wrap gap-2" aria-label="Other filters">
          {urlChips.map((c) => (
            <li key={c.key} className="flex min-h-8 items-center gap-1 rounded-pill border border-highlight bg-highlight-soft pl-3 text-xs font-semibold">
              {c.label}
              <button type="button" aria-label={`Remove filter ${c.label}`} className="flex size-8 items-center justify-center" onClick={() => setFilters(withoutChip(filters, c))}>
                ✕
              </button>
            </li>
          ))}
        </ul>
      )}
      <DataTable<AnyRow>
        label="Expenses"
        rows={rows}
        rowKey={(r) => r.id}
        rowLabel={(r) => `${r.description}, ${r.date}`}
        columns={columns}
        loading={list.isPending}
        error={list.isError ? list.error : undefined}
        onRetry={() => void list.refetch()}
        emptyText={L.filtered ? "No expenses match these filters" : "No expenses yet"}
        sort={sort}
        onSortChange={(s) => L.setSort(nextServerSort(sort, s))}
        tree={tree.data}
        hasMore={list.hasNextPage}
        loadingMore={list.isFetchingNextPage}
        onLoadMore={() => void list.fetchNextPage()}
        onOpen={(r) => setOpened({ row: r })}
        selectable={selectable}
        bulkActions={selectable ? (selected, clear) => <BulkActions tree={tree.data ?? []} labels={categoryLabel} selected={selected} clear={clear} bulk={actions.bulk} refresh={actions.refresh} /> : undefined}
        footer={footer || undefined}
      />
      {opened &&
        tree.data &&
        (ownRow(opened.row) ? (
          <EditPanel key={`${opened.row.id}:${opened.focus ?? ""}`} group={group} row={opened.row} focus={opened.focus} tree={tree.data} onClose={() => setOpened(null)} onChanged={actions.refresh} />
        ) : (
          <OtherGroupPanel key={opened.row.id} groupId={opened.row.group_id as number} row={opened.row} tree={tree.data} onClose={() => setOpened(null)} onChanged={actions.refresh} />
        ))}
    </section>
  );
}

/** Bulk bar actions (053, group scope): each asks in a Dialog, then sends one request. */
function BulkActions({
  tree,
  labels,
  selected,
  clear,
  bulk,
  refresh,
}: {
  tree: CategoryNode[];
  labels: Map<number, string>;
  selected: AnyRow[];
  clear: () => void;
  bulk: ReturnType<typeof useExpenseActions>["bulk"];
  refresh: () => Promise<unknown>;
}) {
  const [confirm, setConfirm] = useState<{ kind: "category"; category: number } | { kind: "delete" } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const n = selected.length;
  const noun = n === 1 ? "1 expense" : `${count(n)} expenses`;
  const run = async () => {
    if (!confirm) return;
    setBusy(true);
    setError(null);
    try {
      const ids = selected.map((r) => r.id);
      await (confirm.kind === "category" ? bulk(ids, "set_category", confirm.category) : bulk(ids, "delete"));
      await refresh();
      setConfirm(null);
      clear();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <div className="w-64">
        <CategoryCombo key={confirm ? "asking" : "idle"} tree={tree} value={null} label="Change category" className="h-9 w-full min-w-0 rounded-sm border border-line bg-card px-2 text-sm text-ink" onChange={(id) => setConfirm({ kind: "category", category: id })} />
      </div>
      <Button variant="danger" className="min-h-9 text-sm" onClick={() => setConfirm({ kind: "delete" })}>
        Delete
      </Button>
      {confirm && (
        <Dialog
          title={confirm.kind === "category" ? `Change category of ${noun} to ${labels.get(confirm.category) ?? "?"}?` : `Delete ${noun}?`}
          confirmLabel={confirm.kind === "category" ? "Change category" : "Delete"}
          danger={confirm.kind === "delete"}
          busy={busy}
          onConfirm={() => void run()}
          onCancel={() => {
            setConfirm(null);
            setError(null);
          }}
        >
          {confirm.kind === "delete" ? "They leave the list and the balances." : null}
          {error && <ErrorText>{error}</ErrorText>}
        </Dialog>
      )}
    </>
  );
}

/** What the data holds about where an expense came from (053: no edit history is stored). */
function Details({ row, groupId }: { row: AnyRow; groupId: number }) {
  const zone = useServerZone();
  return (
    <section aria-label="Details" className="mt-6 border-t border-line pt-4 text-sm">
      <h3 className="mb-2 font-semibold">Details</h3>
      <dl className="grid grid-cols-[8rem_1fr] gap-x-3 gap-y-1">
        <dt className="text-muted">Created</dt>
        <dd data-testid="details-created">{row.created_at ? dateInZone(row.created_at, zone) : "—"}</dd>
        <dt className="text-muted">Source</dt>
        <dd>{SOURCE_LABELS[row.source ?? "manual"] ?? row.source}</dd>
        {row.recurring_rule != null && (
          <>
            <dt className="text-muted">Recurring</dt>
            <dd>
              <Link to={`/g/${groupId}/recurring#rule-${row.recurring_rule}`} className="font-medium text-primary underline">
                From recurring rule ↻
              </Link>
            </dd>
          </>
        )}
      </dl>
    </section>
  );
}

/** The 052 edit panel for one row of `group`, with the Details block; writes via that group's actions. */
function EditPanel({
  group,
  row,
  focus,
  tree,
  onClose,
  onChanged,
}: {
  group: GroupDetail;
  row: AnyRow;
  focus?: PanelField;
  tree: CategoryNode[];
  onClose: () => void;
  onChanged: () => Promise<unknown>;
}) {
  const defaults = useQuery({ queryKey: ["defaults", group.id], queryFn: () => api<CategoryDefaults>("GET", `/groups/${group.id}/category-defaults/`) });
  const actions = useExpenseActions(group, defaults.data);
  const addAgain = useAddAgain();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const write = async (send: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await send();
      await Promise.all([actions.refresh(), onChanged()]);
      onClose();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  if (defaults.isError || defaults.isPending)
    return (
      <SidePanel title="Edit expense" onClose={onClose}>
        {defaults.isError ? <LoadFailure label="this expense" error={defaults.error} retrying={defaults.isFetching} onRetry={() => void defaults.refetch()} /> : <LoadingBlock label="this expense" />}
      </SidePanel>
    );
  return (
    <ExpensePanel
      group={group}
      tree={tree}
      defaults={defaults.data}
      editing={row}
      error={error}
      busy={busy}
      onSubmit={(s: SheetSubmit) => write(() => actions.patch(row.id, s.body))}
      onAddAgain={
        addAgain
          ? () => {
              onClose();
              addAgain(group.id, row);
            }
          : undefined
      }
      onDelete={() => void write(() => actions.destroy(row.id))}
      onClose={onClose}
      after={<Details row={row} groupId={group.id} />}
      focusField={focus}
    />
  );
}

/** A Home row of a linked trip opens in its own group (053): that group's members and writes. */
function OtherGroupPanel({ groupId, row, tree, onClose, onChanged }: { groupId: number; row: AnyRow; tree: CategoryNode[]; onClose: () => void; onChanged: () => Promise<unknown> }) {
  const other = useGroup(String(groupId));
  if (other.isError || other.isPending)
    return (
      <SidePanel title="Edit expense" onClose={onClose}>
        {other.isError ? <LoadFailure label="this expense's group" error={other.error} retrying={other.isFetching} onRetry={() => void other.refetch()} /> : <LoadingBlock label="this expense's group" />}
      </SidePanel>
    );
  return <EditPanel group={other.data} row={row} tree={tree} onClose={onClose} onChanged={onChanged} />;
}
