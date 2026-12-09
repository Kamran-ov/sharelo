import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import { api, type CategoryNode, type ExpensePage, type ExpenseRow, type GroupDetail, type HomeExpenseRow } from "../api";
import { useMe } from "../auth";
import { apiParams, fromSearch, hasFilters, toSearch, type Filters } from "../lib/expenseFilters";

// Ticket 053: the expense list's data, shared by the phone Expenses page and the desktop table.
// The URL is the only filter (032) and sort (053) state.

/** A group-list row, or a Home-list row (032) that also names its group and Home amount. */
export type AnyRow = ExpenseRow & Partial<Pick<HomeExpenseRow, "group_id" | "group_name" | "home_amount_cents">>;

export type ListPage = Omit<ExpensePage, "results"> & { results: AnyRow[]; currency?: string };

export const SORTS = ["-date", "date", "-amount", "amount"] as const;
export type ExpenseSort = (typeof SORTS)[number];
export const DEFAULT_SORT: ExpenseSort = "-date";

export function sortFromSearch(p: URLSearchParams): ExpenseSort {
  const s = p.get("sort");
  return (SORTS as readonly string[]).includes(s ?? "") ? (s as ExpenseSort) : DEFAULT_SORT;
}

/** One page of an expense list (group or Home) with its API filter query; the desktop Insights
 *  panel (054) reads the same pages with explicit filters instead of the URL. */
export const fetchExpensePage = (listUrl: string, filterQuery: string, page: number) => api<ListPage>("GET", `${listUrl}?${filterQuery ? `${filterQuery}&` : ""}page=${page}`);

export const nextExpensePage = (last: ListPage, all: ListPage[]) => (all.reduce((n, p) => n + p.results.length, 0) < last.count ? all.length + 1 : undefined);

export function useExpenseList(group: GroupDetail) {
  const base = `/groups/${group.id}`;
  const [search, setSearch] = useSearchParams();
  const me = useMe();
  const canIncludeTrips = me.data?.profile?.main_group_id === group.id;
  const filters = fromSearch(search);
  const sort = sortFromSearch(search);
  const home = !!filters.home && canIncludeTrips;
  const filtered = hasFilters(filters);
  const params = apiParams(home ? { ...filters, payer: undefined } : filters);
  // The default order is not sent, so a list without a chosen sort asks exactly what it did before 053.
  if (sort !== DEFAULT_SORT) params.set("sort", sort);
  const filterQuery = params.toString();
  const listUrl = home ? "/home/expenses/" : `${base}/expenses/`;
  // A filter change keeps the chosen sort; the sort is the desktop table's, the phone never sets it.
  const setFilters = useCallback(
    (f: Filters) =>
      setSearch(
        (prev) => {
          const next = toSearch(f);
          const s = prev.get("sort");
          if (s) next.set("sort", s);
          return next;
        },
        { replace: true },
      ),
    [setSearch],
  );
  const setSort = useCallback(
    (s: ExpenseSort) =>
      setSearch(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (s === DEFAULT_SORT) next.delete("sort");
          else next.set("sort", s);
          return next;
        },
        { replace: true },
      ),
    [setSearch],
  );

  const list = useInfiniteQuery({
    queryKey: ["expenses", group.id, home, filterQuery],
    queryFn: ({ pageParam }) => fetchExpensePage(listUrl, filterQuery, pageParam),
    initialPageParam: 1,
    getNextPageParam: nextExpensePage,
  });
  const tree = useQuery({ queryKey: ["categories"], queryFn: () => api<CategoryNode[]>("GET", "/categories/") });

  const categoryName = useMemo(() => {
    const names = new Map<number, string>();
    for (const p of tree.data ?? []) for (const k of p.children) names.set(k.id, k.name);
    return names;
  }, [tree.data]);
  const parentName = useMemo(() => {
    const names = new Map<number, string>();
    for (const p of tree.data ?? []) for (const k of p.children) names.set(k.id, p.name);
    return names;
  }, [tree.data]);
  const memberName = (id: number) => group.members.find((m) => m.id === id)?.display_name ?? "?";

  const pages = list.data?.pages ?? [];
  const rows = useMemo(() => pages.flatMap((p) => p.results), [pages]);
  const firstPage = pages[0]?.results;
  const totals = useMemo(() => Object.assign({}, ...pages.map((p) => p.month_totals)) as Record<string, number>, [pages]);
  const summary = pages[0]?.summary;
  const count = pages[0]?.count;
  /** The list's money currency: the Home currency on `home/expenses/`, else the group's. */
  const currency = pages[0]?.currency ?? group.currency;

  return {
    me,
    canIncludeTrips,
    search,
    filters,
    sort,
    home,
    filtered,
    setFilters,
    setSort,
    list,
    tree,
    categoryName,
    parentName,
    memberName,
    pages,
    rows,
    firstPage,
    totals,
    summary,
    count,
    currency,
  };
}
