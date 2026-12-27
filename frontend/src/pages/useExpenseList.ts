import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useCallback, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { api, type CategoryNode, type ExpensePage, type ExpenseRow, type GroupDetail, type HomeExpenseRow } from "../api";
import { useMe } from "../auth";
import { apiParams, fromSearch, hasFilters, listPeople, toSearch, type Filters } from "../lib/expenseFilters";
import { DEFAULT_SORT, readStoredSort, resolveSort, storeSort, type ExpenseSort } from "../lib/expenseSort";
import { useCategories } from "../lib/categories";

// Ticket 053: the expense list's data, shared by the phone Expenses page and the desktop table.
// The URL is the only filter (032) state; the sort (053) is the URL's, else the one remembered on
// this device (057, `lib/expenseSort.ts`).

/** A group-list row, or a Home-list row (032) that also names its group and Home amount. */
export type AnyRow = ExpenseRow & Partial<Pick<HomeExpenseRow, "group_id" | "group_name" | "home_amount_cents">>;

export type ListPage = Omit<ExpensePage, "results"> & { results: AnyRow[]; currency?: string };

export type { ExpenseSort };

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
  const home = !!filters.home && canIncludeTrips;
  const [stored, setStored] = useState(readStoredSort);
  const sort = resolveSort(search.get("sort"), stored, home);
  const filtered = hasFilters(filters);
  const params = apiParams(home ? filters : { ...filters, home: undefined });
  // The default order is not sent, so a list without a chosen sort asks exactly what it did before 053.
  if (sort !== DEFAULT_SORT) params.set("sort", sort);
  const filterQuery = params.toString();
  const listUrl = home ? "/home/expenses/" : `${base}/expenses/`;
  // A filter change keeps the chosen sort.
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
  /** Filters and sort in ONE URL write (057, the phone sheet's Apply): two writes in a row would
   *  each start from the same location and the second would drop the first. */
  const applyFiltersAndSort = useCallback(
    (f: Filters, s: ExpenseSort) => {
      storeSort(s);
      setStored(s === DEFAULT_SORT ? null : s);
      const next = toSearch(f);
      if (s !== DEFAULT_SORT) next.set("sort", s);
      setSearch(next, { replace: true });
    },
    [setSearch],
  );
  const setSort = useCallback(
    (s: ExpenseSort) => {
      storeSort(s);
      setStored(s === DEFAULT_SORT ? null : s);
      setSearch(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (s === DEFAULT_SORT) next.delete("sort");
          else next.set("sort", s);
          return next;
        },
        { replace: true },
      );
    },
    [setSearch],
  );

  const list = useInfiniteQuery({
    queryKey: ["expenses", group.id, home, filterQuery],
    queryFn: ({ pageParam }) => fetchExpensePage(listUrl, filterQuery, pageParam),
    initialPageParam: 1,
    getNextPageParam: nextExpensePage,
  });
  const tree = useCategories(group.id);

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
  /** A person of the filters: a member, or a profile on the Home list (063). */
  const personName = (id: number) => listPeople(group.members, home).find((p) => p.id === id)?.name;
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
    applyFiltersAndSort,
    list,
    tree,
    categoryName,
    parentName,
    memberName,
    personName,
    pages,
    rows,
    firstPage,
    totals,
    summary,
    count,
    currency,
    /** 072: the address this list is read from, so a file is made from the very same question. */
    source: { route: listUrl, query: filterQuery },
  };
}
