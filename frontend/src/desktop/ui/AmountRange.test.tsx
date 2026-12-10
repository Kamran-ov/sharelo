import { fireEvent, render, screen } from "@testing-library/react";

import { roundedBounds } from "../../lib/expenseFilters";
import { formatMoney } from "../../lib/money";
import AmountRange from "./AmountRange";

function show(props: Partial<Parameters<typeof AmountRange>[0]> = {}) {
  const onChange = vi.fn();
  render(<AmountRange currency="EUR" boundMin={320} boundMax={124000} onChange={onChange} {...props} />);
  return onChange;
}

test("bounds come from the list summary", () => {
  show();
  const lo = screen.getByRole("slider", { name: "Lowest amount slider" });
  expect(lo).toHaveAttribute("min", "300");
  expect(lo).toHaveAttribute("max", "124000");
  expect(screen.getByLabelText("Lowest amount")).toHaveAttribute("placeholder", formatMoney(300));
  expect(screen.getByLabelText("Highest amount")).toHaveAttribute("placeholder", formatMoney(124000));
});

test("bounds round outward to whole units", () => {
  expect(roundedBounds(320, 123401)).toEqual({ min: 300, max: 123500 });
  expect(roundedBounds(1200, 1200)).toEqual({ min: 1200, max: 1200 });
  expect(roundedBounds(null, null)).toBeNull();
});

test("AmountRange sends the slider values as min_amount/max_amount cents in the list currency", () => {
  const onChange = show({ currency: "CHF" });
  expect(screen.getByRole("group", { name: "Amount (CHF)" })).toBeInTheDocument();
  const lo = screen.getByRole("slider", { name: "Lowest amount slider" });
  fireEvent.change(lo, { target: { value: "100000" } });
  fireEvent.pointerUp(lo);
  expect(onChange).toHaveBeenLastCalledWith({ min: 100000, max: undefined });
  const hi = screen.getByRole("slider", { name: "Highest amount slider" });
  fireEvent.change(hi, { target: { value: "110000" } });
  fireEvent.keyUp(hi);
  expect(onChange).toHaveBeenLastCalledWith({ min: undefined, max: 110000 });
});

test("empty inputs mean no limit", () => {
  const onChange = show({ min: 5000, max: 9000 });
  const lo = screen.getByLabelText("Lowest amount");
  expect(lo).toHaveValue("50.00");
  fireEvent.change(lo, { target: { value: "" } });
  fireEvent.blur(lo);
  expect(onChange).toHaveBeenLastCalledWith({ min: undefined, max: 9000 });
  fireEvent.change(screen.getByLabelText("Highest amount"), { target: { value: "12.5" } });
  fireEvent.keyDown(screen.getByLabelText("Highest amount"), { key: "Enter" });
  expect(onChange).toHaveBeenLastCalledWith({ min: undefined, max: 1250 });
});

test("a disabled or hidden slider leaves the inputs usable", () => {
  // Equal bounds (one row, or all rows equal): the slider is shown disabled.
  let onChange = show({ boundMin: 1200, boundMax: 1200 });
  expect(screen.getByRole("slider", { name: "Lowest amount slider" })).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Lowest amount"), { target: { value: "10" } });
  fireEvent.blur(screen.getByLabelText("Lowest amount"));
  expect(onChange).toHaveBeenLastCalledWith({ min: 1000, max: undefined });
  document.body.innerHTML = "";
  // No bounds (no row matches the other filters): no slider at all.
  onChange = show({ boundMin: null, boundMax: null });
  expect(screen.queryByRole("slider")).toBeNull();
  expect(screen.getByLabelText("Lowest amount")).toHaveAttribute("placeholder", "Min");
  fireEvent.change(screen.getByLabelText("Lowest amount"), { target: { value: "1000" } });
  fireEvent.keyDown(screen.getByLabelText("Lowest amount"), { key: "Enter" });
  expect(onChange).toHaveBeenLastCalledWith({ min: 100000, max: undefined });
});

test("the label names the Home currency on the Home list", () => {
  show({ currency: "CHF" });
  expect(screen.getByText("Amount (CHF)")).toBeInTheDocument();
});

test("a lowest amount above the highest is refused in place", () => {
  const onChange = show();
  fireEvent.change(screen.getByLabelText("Lowest amount"), { target: { value: "90" } });
  fireEvent.change(screen.getByLabelText("Highest amount"), { target: { value: "10" } });
  fireEvent.blur(screen.getByLabelText("Highest amount"));
  expect(screen.getByRole("alert")).toHaveTextContent("The lowest amount is above the highest");
  expect(onChange).not.toHaveBeenCalled();
});
