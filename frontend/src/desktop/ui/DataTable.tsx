import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

import type { CategoryNode } from "../../api";
import { Button, LoadFailure, LoadingBlock } from "../../components/ui";
import { EditableCell, type CellEdit } from "./EditableCell";

export type SortDir = "asc" | "desc";
export interface Sort {
  id: string;
  dir: SortDir;
}

export interface Column<T> {
  id: string;
  header: string;
  /**
   * 062: interactive header content (the bank review's Include box). Rendered straight into the
   * `<th>`, never inside the sort button, so such a column has no sort control.
   */
  headerCell?: ReactNode;
  cell: (row: T) => ReactNode;
  /** Amounts are "end": right-aligned with tabular numbers. */
  align?: "start" | "end";
  sortValue?: (row: T) => string | number;
  edit?: CellEdit<T>;
  /** A CSS width such as "8rem"; the rest share what is left. */
  width?: string;
}

export const DEFAULT_PAGE_SIZE = 100;

const count = (n: number) => n.toLocaleString("en-US");

/** asc → desc → none. */
export function nextSort(current: Sort | null, id: string): Sort | null {
  if (!current || current.id !== id) return { id, dir: "asc" };
  return current.dir === "asc" ? { id, dir: "desc" } : null;
}

/** Stable: rows with equal values keep their input order. Numbers compare as numbers. */
export function sortRows<T>(rows: T[], columns: Column<T>[], sort: Sort | null): T[] {
  const col = sort && columns.find((c) => c.id === sort.id);
  if (!sort || !col?.sortValue) return rows;
  const value = col.sortValue;
  const sign = sort.dir === "asc" ? 1 : -1;
  return rows
    .map((row, i) => ({ row, i, v: value(row) }))
    .sort((a, b) => {
      const c = typeof a.v === "number" && typeof b.v === "number" ? a.v - b.v : String(a.v).localeCompare(String(b.v));
      return c !== 0 ? sign * c : a.i - b.i;
    })
    .map((x) => x.row);
}

/**
 * The desktop table (052, docs/design/desktop.md "Tables"): sticky header, sortable columns,
 * selection with a bulk bar, roving row focus (↑/↓/Home/End, Enter opens, Space selects),
 * inline cell editing, the 038 load states, and client pages of `pageSize` rows so only one
 * page is ever in the DOM. With server paging (`hasMore`) "select all" covers the loaded rows
 * only, and the bulk bar says so.
 */
export default function DataTable<T>({
  label,
  rows,
  rowKey,
  columns,
  loading,
  error,
  onRetry,
  emptyText = "Nothing here yet.",
  onOpen,
  selectable,
  selectHeader,
  bulkActions,
  pageSize = DEFAULT_PAGE_SIZE,
  hasMore,
  onLoadMore,
  loadingMore,
  sort: controlledSort,
  onSortChange,
  tree,
  rowLabel,
  footer,
}: {
  label: string;
  rows: T[];
  rowKey: (row: T) => string | number;
  columns: Column<T>[];
  loading?: boolean;
  error?: unknown;
  onRetry?: () => void;
  emptyText?: string;
  onOpen?: (row: T) => void;
  selectable?: boolean;
  /** 062: visible text beside the select-all box, where "select" could be confused with another tick column. */
  selectHeader?: string;
  bulkActions?: (selected: T[], clear: () => void) => ReactNode;
  pageSize?: number;
  hasMore?: boolean;
  onLoadMore?: () => void;
  loadingMore?: boolean;
  sort?: Sort | null;
  onSortChange?: (s: Sort | null) => void;
  tree?: CategoryNode[];
  rowLabel?: (row: T) => string;
  /** `<tr>` rows for a `<tfoot>` (053 totals rows); cells line up with `columns` (+1 when selectable). */
  footer?: ReactNode;
}) {
  const [ownSort, setOwnSort] = useState<Sort | null>(null);
  const sort = controlledSort !== undefined ? controlledSort : ownSort;
  const setSort = (s: Sort | null) => (onSortChange ? onSortChange(s) : setOwnSort(s));
  const sorted = useMemo(() => (onSortChange ? rows : sortRows(rows, columns, sort)), [rows, columns, sort, onSortChange]);

  const pages = Math.max(1, Math.ceil(sorted.length / pageSize));
  const [page, setPage] = useState(0);
  const current = Math.min(page, pages - 1);
  const start = current * pageSize;
  const visible = sorted.slice(start, start + pageSize);

  const [selected, setSelected] = useState<Set<string | number>>(new Set());
  const keys = useMemo(() => new Set(rows.map(rowKey)), [rows, rowKey]);
  useEffect(() => {
    setSelected((s) => {
      const kept = new Set([...s].filter((k) => keys.has(k)));
      return kept.size === s.size ? s : kept;
    });
  }, [keys]);
  const selectedRows = rows.filter((r) => selected.has(rowKey(r)));
  const allSelected = rows.length > 0 && selectedRows.length === rows.length;
  const someSelected = selectedRows.length > 0 && !allSelected;
  const headerBox = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (headerBox.current) headerBox.current.indeterminate = someSelected;
  }, [someSelected]);
  const toggle = (k: string | number) =>
    setSelected((s) => {
      const next = new Set(s);
      if (next.has(k)) next.delete(k);
      else next.add(k);
      return next;
    });
  const clear = () => setSelected(new Set());

  const [focusIndex, setFocusIndex] = useState(0);
  const focusAfterPage = useRef<number | null>(null);
  const body = useRef<HTMLTableSectionElement>(null);
  const focusRow = (i: number) => {
    setFocusIndex(i);
    body.current?.querySelectorAll<HTMLTableRowElement>("tr[data-row]")[i]?.focus();
  };
  useEffect(() => {
    if (focusAfterPage.current !== null) {
      focusRow(focusAfterPage.current);
      focusAfterPage.current = null;
    }
  });
  const [editing, setEditing] = useState<{ key: string | number; col: string } | null>(null);

  const rowKeyDown = (e: KeyboardEvent<HTMLTableRowElement>, i: number, row: T) => {
    if (e.target !== e.currentTarget) return;
    const last = visible.length - 1;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (i < last) focusRow(i + 1);
      else if (current < pages - 1) {
        focusAfterPage.current = 0;
        setPage(current + 1);
      }
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (i > 0) focusRow(i - 1);
      else if (current > 0) {
        focusAfterPage.current = pageSize - 1;
        setPage(current - 1);
      }
    } else if (e.key === "Home") {
      e.preventDefault();
      focusRow(0);
    } else if (e.key === "End") {
      e.preventDefault();
      focusRow(last);
    } else if (e.key === "Enter") {
      e.preventDefault();
      onOpen?.(row);
    } else if (e.key === " " && selectable) {
      e.preventDefault();
      toggle(rowKey(row));
    } else if (e.key === "F2") {
      const col = columns.find((c) => c.edit);
      if (col) {
        e.preventDefault();
        setEditing({ key: rowKey(row), col: col.id });
      }
    } else if (e.key === "ArrowRight") {
      const cell = e.currentTarget.querySelector<HTMLElement>("[data-editable]");
      if (cell) {
        e.preventDefault();
        cell.focus();
      }
    }
  };

  if (loading) return <LoadingBlock label={label} />;
  if (error) return <LoadFailure label={label} error={error} onRetry={onRetry ?? (() => {})} />;

  const span = columns.length + (selectable ? 1 : 0);
  return (
    <div className="flex flex-col gap-2">
      {selectable && selectedRows.length > 0 && (
        <div role="region" aria-label="Selection" className="flex flex-wrap items-center gap-3 rounded-md border border-highlight bg-highlight-soft px-4 py-2 text-sm">
          <span className="font-semibold" data-testid="selected-count">
            {count(selectedRows.length)} selected
            {hasMore ? " · more not loaded" : ""}
          </span>
          {bulkActions?.(selectedRows, clear)}
          <Button variant="ghost" className="min-h-9 text-sm" onClick={clear}>
            Clear
          </Button>
        </div>
      )}
      <div className="overflow-x-auto rounded-card border border-line bg-card">
        <table aria-label={label} className="w-full border-collapse text-sm">
          <thead className="sticky top-0 z-10 bg-card">
            <tr className="border-b border-line">
              {selectable && (
                <th scope="col" className={`${selectHeader ? "" : "w-10 "}px-3 text-left font-semibold text-muted`}>
                  <span className="inline-flex items-center gap-2">
                  <input
                    ref={headerBox}
                    type="checkbox"
                    className="size-4"
                    aria-label={hasMore ? "Select all loaded rows" : "Select all rows"}
                    checked={allSelected}
                    disabled={rows.length === 0}
                    onChange={() => setSelected(allSelected ? new Set() : new Set(rows.map(rowKey)))}
                  />
                  {selectHeader}
                  </span>
                </th>
              )}
              {columns.map((c) => {
                const dir = sort?.id === c.id ? sort.dir : null;
                const sortable = !!c.sortValue && c.headerCell === undefined;
                const ariaSort = !sortable ? undefined : dir === "asc" ? "ascending" : dir === "desc" ? "descending" : "none";
                return (
                  <th
                    key={c.id}
                    scope="col"
                    aria-sort={ariaSort}
                    style={c.width ? { width: c.width } : undefined}
                    className={`h-(--table-row-height) px-3 font-semibold text-muted ${c.align === "end" ? "text-right" : "text-left"}`}
                  >
                    {c.headerCell !== undefined ? (
                      c.headerCell
                    ) : c.sortValue ? (
                      <button type="button" className={`inline-flex items-center gap-1 rounded-sm hover:text-ink ${c.align === "end" ? "flex-row-reverse" : ""}`} onClick={() => setSort(nextSort(sort, c.id))}>
                        {c.header}
                        <span aria-hidden="true" className="w-3 text-xs">
                          {dir === "asc" ? "▲" : dir === "desc" ? "▼" : ""}
                        </span>
                      </button>
                    ) : (
                      c.header
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody ref={body}>
            {visible.length === 0 && (
              <tr>
                <td colSpan={span} className="px-3 py-6 text-center text-muted">
                  {emptyText}
                </td>
              </tr>
            )}
            {visible.map((row, i) => {
              const k = rowKey(row);
              const isSel = selected.has(k);
              return (
                <tr
                  key={k}
                  data-row="true"
                  aria-selected={selectable ? isSel : undefined}
                  aria-label={rowLabel?.(row)}
                  tabIndex={i === Math.min(focusIndex, visible.length - 1) ? 0 : -1}
                  onFocus={(e) => e.target === e.currentTarget && setFocusIndex(i)}
                  onKeyDown={(e) => rowKeyDown(e, i, row)}
                  onClick={() => onOpen?.(row)}
                  className={`h-(--table-row-height) cursor-default border-b border-line-subtle outline-none last:border-b-0 hover:bg-sunken focus-visible:bg-sunken focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary ${isSel ? "bg-highlight-soft" : ""}`}
                >
                  {selectable && (
                    <td className="px-3" onClick={(e) => e.stopPropagation()}>
                      <input type="checkbox" tabIndex={-1} className="size-4" aria-label={`Select ${rowLabel?.(row) ?? `row ${start + i + 1}`}`} checked={isSel} onChange={() => toggle(k)} />
                    </td>
                  )}
                  {columns.map((c) => (
                    <td key={c.id} className={`px-3 align-middle ${c.align === "end" ? "text-right tabular-nums" : "text-left"}`}>
                      {c.edit ? (
                        <EditableCell
                          row={row}
                          edit={c.edit}
                          tree={tree}
                          editing={editing?.key === k && editing.col === c.id}
                          onStart={() => setEditing({ key: k, col: c.id })}
                          onDone={() => setEditing(null)}
                        >
                          {c.cell(row)}
                        </EditableCell>
                      ) : (
                        c.cell(row)
                      )}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
          {footer && <tfoot className="border-t border-line font-semibold">{footer}</tfoot>}
        </table>
      </div>
      {(pages > 1 || hasMore) && (
        <nav aria-label={`${label} pages`} className="flex items-center justify-between gap-3 text-sm text-muted">
          <span data-testid="page-range">
            {sorted.length === 0 ? "No rows" : `Rows ${count(start + 1)}–${count(start + visible.length)} of ${count(sorted.length)}${hasMore ? "+" : ""}`}
          </span>
          <span className="flex gap-2">
            {pages > 1 && (
              <>
                <Button className="min-h-9" disabled={current === 0} onClick={() => setPage(current - 1)}>
                  Previous
                </Button>
                <Button className="min-h-9" disabled={current >= pages - 1} onClick={() => setPage(current + 1)}>
                  Next
                </Button>
              </>
            )}
            {hasMore && current >= pages - 1 && (
              <Button className="min-h-9" disabled={loadingMore} onClick={onLoadMore}>
                Load more
              </Button>
            )}
          </span>
        </nav>
      )}
    </div>
  );
}
