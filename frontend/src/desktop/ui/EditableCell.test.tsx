import { act, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";

import { ApiError } from "../../api";
import { tree } from "../testkit";
import { AMOUNT_REQUIRED, EditableCell, type CellEdit, type EditKind } from "./EditableCell";

interface Row {
  description: string;
  cents: number;
  date: string;
  category: number;
}
const row: Row = { description: "Rent", cents: 4210, date: "2026-10-01", category: 12 };

const FIELDS: Record<EditKind, keyof Row> = { text: "description", amount: "cents", date: "date", category: "category" };

function Cell({ kind, save }: { kind: EditKind; save: CellEdit<Row>["save"] }) {
  const [editing, setEditing] = useState(false);
  const edit: CellEdit<Row> = { kind, value: (r) => r[FIELDS[kind]], save, label: () => `Field ${kind}` };
  return (
    <EditableCell row={row} edit={edit} tree={tree} editing={editing} onStart={() => setEditing(true)} onDone={() => setEditing(false)}>
      shown
    </EditableCell>
  );
}

function start(kind: EditKind, save: CellEdit<Row>["save"] = vi.fn(async () => {})) {
  render(<Cell kind={kind} save={save} />);
  fireEvent.keyDown(screen.getByRole("button", { name: `Edit Field ${kind}` }), { key: "Enter" });
  return save;
}

test("test_enter_saves_the_edited_value", async () => {
  const save = start("text");
  const input = screen.getByRole("textbox", { name: "Field text" });
  expect(input).toHaveValue("Rent");
  fireEvent.change(input, { target: { value: "Rent December" } });
  fireEvent.keyDown(input, { key: "Enter" });
  await act(async () => {});
  expect(save).toHaveBeenCalledWith(row, "Rent December");
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(screen.getByRole("button", { name: "Edit Field text" })).toHaveFocus();
});

test("test_escape_cancels_and_restores", async () => {
  const save = start("text");
  const input = screen.getByRole("textbox", { name: "Field text" });
  fireEvent.change(input, { target: { value: "Something else" } });
  fireEvent.keyDown(input, { key: "Escape" });
  await act(async () => {});
  expect(save).not.toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "Edit Field text" })).toHaveTextContent("shown");
  fireEvent.keyDown(screen.getByRole("button", { name: "Edit Field text" }), { key: "F2" });
  expect(screen.getByRole("textbox", { name: "Field text" })).toHaveValue("Rent");
});

test("test_amount_is_saved_as_integer_cents", async () => {
  const save = start("amount");
  const input = screen.getByRole("textbox", { name: "Field amount" });
  expect(input).toHaveValue("42.10");
  fireEvent.change(input, { target: { value: "19,99" } });
  fireEvent.keyDown(input, { key: "Enter" });
  await act(async () => {});
  expect(save).toHaveBeenCalledWith(row, 1999);
  expect(Number.isInteger((save as ReturnType<typeof vi.fn>).mock.calls[0][1])).toBe(true);
});

test("test_unparseable_amount_is_refused_without_saving", async () => {
  const save = start("amount");
  const input = screen.getByRole("textbox", { name: "Field amount" });
  fireEvent.change(input, { target: { value: "12.345" } });
  fireEvent.keyDown(input, { key: "Enter" });
  await act(async () => {});
  expect(save).not.toHaveBeenCalled();
  expect(screen.getByRole("alert")).toHaveTextContent(AMOUNT_REQUIRED);
  expect(input).toHaveAttribute("aria-invalid", "true");
});

test("test_save_error_is_shown_on_the_cell_and_editor_stays_open", async () => {
  const save = vi.fn(async () => {
    throw new ApiError(400, "amount_too_large", "Amount is too large for this split");
  });
  start("amount", save);
  const input = screen.getByRole("textbox", { name: "Field amount" });
  fireEvent.change(input, { target: { value: "99999.00" } });
  fireEvent.keyDown(input, { key: "Enter" });
  await act(async () => {});
  expect(save).toHaveBeenCalledWith(row, 9999900);
  expect(screen.getByRole("alert")).toHaveTextContent("Amount is too large for this split");
  expect(screen.getByRole("textbox", { name: "Field amount" })).toHaveValue("99999.00");
});

test("test_date_cell_saves_iso_date", async () => {
  const save = start("date");
  const input = screen.getByLabelText("Field date");
  expect(input).toHaveAttribute("type", "date");
  fireEvent.change(input, { target: { value: "2026-12-24" } });
  fireEvent.keyDown(input, { key: "Enter" });
  await act(async () => {});
  expect(save).toHaveBeenCalledWith(row, "2026-12-24");
});

test("test_category_combo_filters_by_typed_text_and_picks_with_enter", async () => {
  const save = start("category");
  const combo = screen.getByRole("combobox", { name: "Field category" });
  expect(combo).toHaveValue("Food and drink › Groceries");
  fireEvent.change(combo, { target: { value: "gen" } });
  expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual(["Uncategorized › General"]);
  fireEvent.keyDown(combo, { key: "Enter" });
  await act(async () => {});
  expect(save).toHaveBeenCalledWith(row, 21);
});

test("test_unchanged_value_closes_without_saving", async () => {
  const save = start("text");
  fireEvent.keyDown(screen.getByRole("textbox", { name: "Field text" }), { key: "Enter" });
  await act(async () => {});
  expect(save).not.toHaveBeenCalled();
  expect(screen.queryByRole("textbox")).toBeNull();
});
