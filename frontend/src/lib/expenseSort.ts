/**
 * Ticket 057: the expense list's sort, one table for the desktop headers and the phone "Sort
 * by" select. The server orders (`services/search.py:order_rows`); this file only names the
 * choices and remembers the last one per device. The URL wins over the remembered sort.
 */

export const SORT_COLUMNS = ["date", "amount", "description", "category", "payer", "share", "split", "source"] as const;
export type SortColumn = (typeof SORT_COLUMNS)[number];
export type ExpenseSort = SortColumn | `-${SortColumn}`;
export const DEFAULT_SORT: ExpenseSort = "-date";
export const SORTS: readonly ExpenseSort[] = SORT_COLUMNS.flatMap((c) => [`-${c}` as ExpenseSort, c]);

/** On Home the Paid by and My share cells are blank for linked-trip rows: the server refuses them. */
const HOME_EXCLUDED: readonly SortColumn[] = ["payer", "share"];

export const STORAGE_KEY = "sharelo.expenses.sort";

export const columnOf = (s: ExpenseSort): SortColumn => s.replace("-", "") as SortColumn;

export function allowedSort(s: ExpenseSort, home: boolean): boolean {
  return !home || !HOME_EXCLUDED.includes(columnOf(s));
}

export function isSort(v: string | null | undefined): v is ExpenseSort {
  return (SORTS as readonly string[]).includes(v ?? "");
}

/** The phone's "Sort by" options, in the scope's allowed set. */
export const SORT_LABELS: Record<ExpenseSort, string> = {
  "-date": "Date — newest first",
  date: "Date — oldest first",
  "-amount": "Amount — highest first",
  amount: "Amount — lowest first",
  description: "Description — A to Z",
  "-description": "Description — Z to A",
  category: "Category — A to Z",
  "-category": "Category — Z to A",
  payer: "Paid by — A to Z",
  "-payer": "Paid by — Z to A",
  "-share": "My share — highest first",
  share: "My share — lowest first",
  split: "Split type — A to Z",
  "-split": "Split type — Z to A",
  source: "Source — A to Z",
  "-source": "Source — Z to A",
};

export function sortOptions(home: boolean): { value: ExpenseSort; label: string }[] {
  const order: ExpenseSort[] = SORT_COLUMNS.flatMap((c) => (c === "date" || c === "amount" || c === "share" ? [`-${c}` as ExpenseSort, c] : [c, `-${c}` as ExpenseSort]));
  return order.filter((s) => allowedSort(s, home)).map((value) => ({ value, label: SORT_LABELS[value] }));
}

export function readStoredSort(): ExpenseSort | null {
  try {
    const v = window.localStorage.getItem(STORAGE_KEY);
    return isSort(v) ? v : null;
  } catch {
    return null; // private mode or blocked storage: the default
  }
}

export function storeSort(s: ExpenseSort): void {
  try {
    if (s === DEFAULT_SORT) window.localStorage.removeItem(STORAGE_KEY);
    else window.localStorage.setItem(STORAGE_KEY, s);
  } catch {
    // remembering is a convenience only
  }
}

/** The sort in effect: the URL's, else the remembered one, else newest first; never one the
 *  scope refuses. */
export function resolveSort(urlSort: string | null, stored: ExpenseSort | null, home: boolean): ExpenseSort {
  const picked = isSort(urlSort) ? urlSort : stored ?? DEFAULT_SORT;
  return allowedSort(picked, home) ? picked : DEFAULT_SORT;
}
