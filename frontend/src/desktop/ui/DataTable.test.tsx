import { act, fireEvent, render, screen, within } from "@testing-library/react";

import { ApiError } from "../../api";
import { tree } from "../testkit";
import DataTable, { type Column } from "./DataTable";

interface Row {
  id: number;
  name: string;
  cents: number;
  category: number;
  date: string;
}

const rows: Row[] = [
  { id: 1, name: "Bread", cents: 250, category: 12, date: "2026-11-02" },
  { id: 2, name: "Apples", cents: 1200, category: 12, date: "2026-11-01" },
  { id: 3, name: "Cinema", cents: 900, category: 21, date: "2026-11-03" },
  { id: 4, name: "Apples", cents: 300, category: 12, date: "2026-11-04" },
];

const columns: Column<Row>[] = [
  { id: "name", header: "Description", cell: (r) => r.name, sortValue: (r) => r.name },
  { id: "amount", header: "Amount", cell: (r) => (r.cents / 100).toFixed(2), align: "end", sortValue: (r) => r.cents },
];

const amounts = () =>
  screen
    .getAllByRole("row")
    .slice(1)
    .map((tr) => within(tr).getAllByRole("cell").at(-1)?.textContent);

function show(extra: Partial<Parameters<typeof DataTable<Row>>[0]> = {}) {
  return render(<DataTable<Row> label="Expenses" rows={rows} rowKey={(r) => r.id} columns={columns} rowLabel={(r) => r.name} {...extra} />);
}

test("test_sort_cycles_asc_desc_none_and_numbers_sort_numerically", () => {
  show();
  const header = screen.getByRole("columnheader", { name: /Amount/ });
  expect(header).toHaveAttribute("aria-sort", "none");
  fireEvent.click(within(header).getByRole("button"));
  expect(header).toHaveAttribute("aria-sort", "ascending");
  // 250 < 300 < 900 < 1200: a text sort would put "1200" first.
  expect(amounts()).toEqual(["2.50", "3.00", "9.00", "12.00"]);
  fireEvent.click(within(header).getByRole("button"));
  expect(header).toHaveAttribute("aria-sort", "descending");
  expect(amounts()).toEqual(["12.00", "9.00", "3.00", "2.50"]);
  fireEvent.click(within(header).getByRole("button"));
  expect(header).toHaveAttribute("aria-sort", "none");
  expect(amounts()).toEqual(["2.50", "12.00", "9.00", "3.00"]);
});

test("test_sort_is_stable_for_ties", () => {
  show();
  fireEvent.click(within(screen.getByRole("columnheader", { name: /Description/ })).getByRole("button"));
  // The two "Apples" rows keep their input order (12.00 before 3.00).
  expect(amounts()).toEqual(["12.00", "3.00", "2.50", "9.00"]);
});

test("test_amount_columns_are_end_aligned_tabular", () => {
  show();
  const cell = within(screen.getAllByRole("row")[1]).getAllByRole("cell").at(-1)!;
  expect(cell).toHaveClass("text-right", "tabular-nums");
  expect(screen.getByRole("columnheader", { name: /Amount/ })).toHaveClass("text-right");
});

test("test_select_all_selects_every_row_and_shows_bulk_bar", () => {
  const action = vi.fn();
  show({ selectable: true, bulkActions: (sel) => <button onClick={() => action(sel.map((r) => r.id))}>Delete selected</button> });
  expect(screen.queryByRole("region", { name: "Selection" })).toBeNull();
  fireEvent.click(screen.getByRole("checkbox", { name: "Select all rows" }));
  const bar = screen.getByRole("region", { name: "Selection" });
  expect(within(bar).getByTestId("selected-count")).toHaveTextContent("4 selected");
  fireEvent.click(within(bar).getByRole("button", { name: "Delete selected" }));
  expect(action).toHaveBeenCalledWith([1, 2, 3, 4]);
  fireEvent.click(within(bar).getByRole("button", { name: "Clear" }));
  expect(screen.queryByRole("region", { name: "Selection" })).toBeNull();
});

test("test_bulk_bar_hidden_with_no_selection", () => {
  show({ selectable: true, bulkActions: () => <button>Act</button> });
  expect(screen.queryByRole("region", { name: "Selection" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Act" })).toBeNull();
});

test("test_select_all_is_indeterminate_when_partial", () => {
  show({ selectable: true });
  fireEvent.click(screen.getByRole("checkbox", { name: "Select Cinema" }));
  const all = screen.getByRole("checkbox", { name: "Select all rows" }) as HTMLInputElement;
  expect(all.indeterminate).toBe(true);
  expect(all.checked).toBe(false);
  fireEvent.click(all);
  expect(all.indeterminate).toBe(false);
  expect(all.checked).toBe(true);
});

test("test_select_all_with_more_pages_says_more_not_loaded", () => {
  show({ selectable: true, hasMore: true, onLoadMore: () => {} });
  fireEvent.click(screen.getByRole("checkbox", { name: "Select all loaded rows" }));
  expect(screen.getByTestId("selected-count")).toHaveTextContent("4 selected · more not loaded");
});

test("test_select_all_without_more_pages_has_no_not_loaded_note", () => {
  show({ selectable: true });
  fireEvent.click(screen.getByRole("checkbox", { name: "Select all rows" }));
  expect(screen.getByTestId("selected-count")).toHaveTextContent(/^4 selected$/);
});

const many: Row[] = Array.from({ length: 1500 }, (_, i) => ({ id: i + 1, name: `Row ${i + 1}`, cents: i, category: 12, date: "2026-11-01" }));

test("test_selection_survives_sort_and_paging", () => {
  render(<DataTable<Row> label="Many" rows={many} rowKey={(r) => r.id} columns={columns} rowLabel={(r) => r.name} selectable />);
  fireEvent.click(screen.getByRole("checkbox", { name: "Select Row 2" }));
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "Select Row 150" }));
  fireEvent.click(within(screen.getByRole("columnheader", { name: /Amount/ })).getByRole("button"));
  fireEvent.click(within(screen.getByRole("columnheader", { name: /Amount/ })).getByRole("button"));
  expect(screen.getByTestId("selected-count")).toHaveTextContent("2 selected");
});

test("test_only_one_page_of_1500_rows_is_in_the_dom", () => {
  render(<DataTable<Row> label="Many" rows={many} rowKey={(r) => r.id} columns={columns} />);
  expect(screen.getAllByRole("row")).toHaveLength(101);
  expect(screen.getByTestId("page-range")).toHaveTextContent("Rows 1–100 of 1,500");
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  expect(screen.getByTestId("page-range")).toHaveTextContent("Rows 101–200 of 1,500");
  expect(screen.getAllByRole("row")).toHaveLength(101);
});

test("test_arrow_keys_move_focus_and_enter_opens", () => {
  const onOpen = vi.fn();
  show({ onOpen });
  const trs = screen.getAllByRole("row").slice(1);
  expect(trs.map((t) => t.tabIndex)).toEqual([0, -1, -1, -1]);
  act(() => trs[0].focus());
  fireEvent.keyDown(trs[0], { key: "ArrowDown" });
  expect(document.activeElement).toBe(trs[1]);
  fireEvent.keyDown(trs[1], { key: "End" });
  expect(document.activeElement).toBe(trs[3]);
  fireEvent.keyDown(trs[3], { key: "ArrowUp" });
  expect(document.activeElement).toBe(trs[2]);
  fireEvent.keyDown(trs[2], { key: "Enter" });
  expect(onOpen).toHaveBeenCalledWith(rows[2]);
  expect(screen.getAllByRole("row").slice(1).map((t) => t.tabIndex)).toEqual([-1, -1, 0, -1]);
});

test("test_space_toggles_selection", () => {
  show({ selectable: true });
  const tr = screen.getAllByRole("row")[2];
  act(() => tr.focus());
  fireEvent.keyDown(tr, { key: " " });
  expect(tr).toHaveAttribute("aria-selected", "true");
  fireEvent.keyDown(tr, { key: " " });
  expect(tr).toHaveAttribute("aria-selected", "false");
});

test("test_arrow_down_on_last_row_goes_to_next_page", () => {
  render(<DataTable<Row> label="Many" rows={many} rowKey={(r) => r.id} columns={columns} rowLabel={(r) => r.name} />);
  const last = screen.getAllByRole("row")[100];
  act(() => last.focus());
  fireEvent.keyDown(last, { key: "ArrowDown" });
  expect(screen.getByTestId("page-range")).toHaveTextContent("Rows 101–200 of 1,500");
  expect(document.activeElement).toHaveAttribute("aria-label", "Row 101");
});

test("test_loading_error_with_retry_and_empty_states", () => {
  const { rerender } = render(<DataTable<Row> label="expenses" rows={[]} rowKey={(r) => r.id} columns={columns} loading />);
  expect(screen.getByLabelText("Loading expenses")).toBeInTheDocument();
  const retry = vi.fn();
  rerender(<DataTable<Row> label="expenses" rows={[]} rowKey={(r) => r.id} columns={columns} error={new ApiError(500, "server_error", "")} onRetry={retry} />);
  fireEvent.click(screen.getByRole("button", { name: /Retry/ }));
  expect(retry).toHaveBeenCalled();
  rerender(<DataTable<Row> label="expenses" rows={[]} rowKey={(r) => r.id} columns={columns} emptyText="No expenses yet." />);
  expect(screen.getByText("No expenses yet.")).toBeInTheDocument();
});

test("test_category_column_edits_through_the_combo", async () => {
  const save = vi.fn(async () => {});
  const cols: Column<Row>[] = [
    ...columns,
    { id: "cat", header: "Category", cell: (r) => String(r.category), edit: { kind: "category", value: (r) => r.category, save, label: (r) => `Category of ${r.name}` } },
  ];
  render(<DataTable<Row> label="Expenses" rows={rows} rowKey={(r) => r.id} columns={cols} tree={tree} rowLabel={(r) => r.name} />);
  fireEvent.doubleClick(screen.getByRole("button", { name: "Edit Category of Cinema" }));
  const combo = screen.getByRole("combobox", { name: "Category of Cinema" });
  fireEvent.change(combo, { target: { value: "dining" } });
  fireEvent.keyDown(combo, { key: "Enter" });
  await act(async () => {});
  expect(save).toHaveBeenCalledWith(rows[2], 11);
});

// ---- 062 ----

test("test_select_header_label_only_when_asked", () => {
  const { unmount } = show({ selectable: true });
  expect(screen.getAllByRole("columnheader")[0].textContent).toBe("");
  unmount();
  show({ selectable: true, selectHeader: "Select" });
  const first = screen.getAllByRole("columnheader")[0];
  expect(first).toHaveTextContent("Select");
  expect(within(first).getByRole("checkbox", { name: "Select all rows" })).toBeInTheDocument();
});

test("test_header_cell_is_never_inside_the_sort_button", () => {
  const toggle = vi.fn();
  const withBox: Column<Row>[] = [
    // sortValue given on purpose: a headerCell column still gets no sort control.
    { id: "tick", header: "Tick", headerCell: <input type="checkbox" aria-label="Tick all" onChange={toggle} />, cell: () => "", sortValue: (r) => r.cents },
    ...columns,
  ];
  show({ columns: withBox });
  const th = screen.getAllByRole("columnheader")[0];
  expect(th.querySelector("button")).toBeNull();
  expect(th).not.toHaveAttribute("aria-sort");
  const before = amounts();
  fireEvent.click(within(th).getByRole("checkbox", { name: "Tick all" }));
  expect(toggle).toHaveBeenCalledTimes(1);
  expect(amounts()).toEqual(before);
});
