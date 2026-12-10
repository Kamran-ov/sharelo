import { fireEvent, render, screen, within } from "@testing-library/react";

import { makeGroup, tree } from "../desktop/testkit";
import type { Filters } from "../lib/expenseFilters";
import type { ExpenseSort } from "../lib/expenseSort";
import FilterSheet from "./FilterSheet";

function show(props: Partial<Parameters<typeof FilterSheet>[0]> = {}) {
  const onApply = vi.fn<(f: Filters, s: ExpenseSort) => void>();
  render(<FilterSheet group={makeGroup()} tree={tree} value={{}} canIncludeTrips onApply={onApply} onClose={() => {}} {...props} />);
  return onApply;
}

const apply = () => fireEvent.click(screen.getByRole("button", { name: "Show results" }));

test("Sort by is in the sheet and applies", () => {
  const onApply = show({ sort: "-date" });
  const select = screen.getByRole("combobox", { name: "Sort by" });
  expect(select).toHaveValue("-date");
  fireEvent.change(select, { target: { value: "-amount" } });
  apply();
  expect(onApply).toHaveBeenLastCalledWith({}, "-amount");
});

test("Sort by on Home has no Paid by or My share", () => {
  show({ value: { home: true }, home: true, currency: "CHF" });
  const options = within(screen.getByRole("combobox", { name: "Sort by" }))
    .getAllByRole("option")
    .map((o) => o.getAttribute("value"));
  expect(options).not.toContain("payer");
  expect(options).not.toContain("-share");
  expect(options).toContain("-amount");
});

test("split chips combine with category and date", () => {
  const onApply = show();
  const split = screen.getByRole("group", { name: "Split type" });
  fireEvent.click(within(split).getByRole("button", { name: "Personal" }));
  fireEvent.click(within(split).getByRole("button", { name: "Equal" }));
  expect(within(split).getByRole("button", { name: "Any split" })).toHaveAttribute("aria-pressed", "false");
  fireEvent.change(screen.getByRole("combobox", { name: "Category" }), { target: { value: "12" } });
  fireEvent.change(screen.getByLabelText("From date"), { target: { value: "2026-10-01" } });
  fireEvent.change(screen.getByLabelText("To date"), { target: { value: "2026-10-31" } });
  apply();
  expect(onApply).toHaveBeenLastCalledWith({ splitTypes: ["equal", "personal"], category: 12, from: "2026-10-01", to: "2026-10-31" }, "-date");
  // Unticking every type means any split again.
  fireEvent.click(within(split).getByRole("button", { name: "Personal" }));
  fireEvent.click(within(split).getByRole("button", { name: "Equal" }));
  apply();
  expect(onApply.mock.lastCall?.[0]).not.toHaveProperty("splitTypes");
});

test("amount legend names the list currency", () => {
  show({ value: { home: true }, home: true, currency: "CHF", bounds: { count: 3, total_cents: 0, our_share_cents: 0, amount_min_cents: 320, amount_max_cents: 124000 } });
  expect(screen.getByText("Amount (CHF)")).toBeInTheDocument();
  expect(screen.getByLabelText("Lowest amount")).toHaveAttribute("placeholder", "from 3.00");
  expect(screen.getByLabelText("Highest amount")).toHaveAttribute("placeholder", "up to 1,240.00");
});

test("the group currency labels the amount on a group list", () => {
  show({ currency: "EUR" });
  expect(screen.getByText("Amount (EUR)")).toBeInTheDocument();
  expect(screen.getByLabelText("Lowest amount")).toHaveAttribute("placeholder", "Min");
});
