import { act, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";

import Dialog from "./Dialog";

function Page({ onConfirm }: { onConfirm: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button onClick={() => setOpen(true)}>Delete…</button>
      {open && (
        <Dialog title="Delete this expense?" confirmLabel="Delete for good" danger onConfirm={onConfirm} onCancel={() => setOpen(false)}>
          Rent
        </Dialog>
      )}
    </>
  );
}

function open(onConfirm = vi.fn()) {
  render(<Page onConfirm={onConfirm} />);
  const opener = screen.getByRole("button", { name: "Delete…" });
  act(() => opener.focus());
  fireEvent.click(opener);
  return { opener, onConfirm };
}

test("test_escape_cancels", () => {
  const { onConfirm } = open();
  expect(screen.getByRole("alertdialog", { name: "Delete this expense?" })).toHaveAttribute("aria-modal", "true");
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByRole("alertdialog")).toBeNull();
  expect(onConfirm).not.toHaveBeenCalled();
});

test("test_focus_is_trapped_and_returned", () => {
  const { opener } = open();
  const cancel = screen.getByRole("button", { name: "Cancel" });
  const confirm = screen.getByRole("button", { name: "Delete for good" });
  expect(cancel).toHaveFocus();
  act(() => confirm.focus());
  fireEvent.keyDown(confirm, { key: "Tab" });
  expect(cancel).toHaveFocus();
  fireEvent.keyDown(cancel, { key: "Tab", shiftKey: true });
  expect(confirm).toHaveFocus();
  fireEvent.click(cancel);
  expect(opener).toHaveFocus();
});

test("test_confirm_calls_the_action_once", () => {
  const { onConfirm } = open();
  fireEvent.click(screen.getByRole("button", { name: "Delete for good" }));
  expect(onConfirm).toHaveBeenCalledTimes(1);
});
