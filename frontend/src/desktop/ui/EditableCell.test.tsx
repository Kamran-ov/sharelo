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
  payer: string;
  notes: string;
}
const row: Row = { description: "Rent", cents: 4210, date: "2026-10-01", category: 12, payer: "1", notes: "line one\nline two" };

const FIELDS: Record<EditKind, keyof Row> = { text: "description", amount: "cents", date: "date", category: "category", select: "payer", multiline: "notes" };
const OPTIONS = [
  { value: "1", label: "Ann" },
  { value: "2", label: "Bea" },
];

function Cell({ kind, save }: { kind: EditKind; save: CellEdit<Row>["save"] }) {
  const [editing, setEditing] = useState(false);
  const edit: CellEdit<Row> = { kind, value: (r) => r[FIELDS[kind]], save, label: () => `Field ${kind}`, options: () => OPTIONS };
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

test("select editor saves on Enter and cancels on Esc", async () => {
  const save = start("select");
  const select = screen.getByRole("combobox", { name: "Field select" });
  expect(select).toHaveValue("1");
  fireEvent.change(select, { target: { value: "2" } });
  await act(async () => {});
  expect(save).toHaveBeenCalledWith(row, "2");
  expect(screen.queryByRole("combobox", { name: "Field select" })).toBeNull();

  const untouched = vi.fn(async () => {});
  document.body.innerHTML = "";
  start("select", untouched);
  fireEvent.keyDown(screen.getByRole("combobox", { name: "Field select" }), { key: "Escape" });
  expect(screen.queryByRole("combobox", { name: "Field select" })).toBeNull();
  expect(untouched).not.toHaveBeenCalled();
});

test("multiline editor saves on Enter and keeps Shift+Enter newlines", async () => {
  const save = start("multiline");
  const area = screen.getByRole("textbox", { name: "Field multiline" });
  expect(area.tagName).toBe("TEXTAREA");
  expect(area).toHaveValue("line one\nline two");
  fireEvent.keyDown(area, { key: "Enter", shiftKey: true });
  expect(save).not.toHaveBeenCalled(); // Shift+Enter is a new line, not a save
  fireEvent.change(area, { target: { value: "line one\nline 2\n" } });
  fireEvent.keyDown(area, { key: "Enter" });
  await act(async () => {});
  expect(save).toHaveBeenCalledWith(row, "line one\nline 2\n");
});
