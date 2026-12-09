import { act, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";

import SidePanel from "./SidePanel";

function Page() {
  const [open, setOpen] = useState(false);
  const [, setTick] = useState(0);
  const [text, setText] = useState("");
  return (
    <>
      <button onClick={() => setOpen(true)}>Open</button>
      <button onClick={() => setTick((t) => t + 1)}>Main list button</button>
      {open && (
        <SidePanel title="Details" onClose={() => setOpen(false)}>
          <label>
            Name
            <input
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                setTick((t) => t + 1); // a parent re-render with a new inline onClose
              }}
            />
          </label>
        </SidePanel>
      )}
    </>
  );
}

test("test_escape_closes_and_focus_returns_to_opener", () => {
  render(<Page />);
  const opener = screen.getByRole("button", { name: "Open" });
  act(() => opener.focus());
  fireEvent.click(opener);
  expect(screen.getByRole("dialog", { name: "Details" })).toBeInTheDocument();
  expect(screen.getByRole("textbox", { name: "Name" })).toHaveFocus();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(opener).toHaveFocus();
});

test("test_panel_is_not_modal_and_main_content_stays_reachable", () => {
  render(<Page />);
  fireEvent.click(screen.getByRole("button", { name: "Open" }));
  expect(screen.getByRole("dialog", { name: "Details" })).toHaveAttribute("aria-modal", "false");
  fireEvent.click(screen.getByRole("button", { name: "Main list button" }));
  expect(screen.getByRole("dialog", { name: "Details" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("test_effect_runs_once_per_opening", () => {
  render(<Page />);
  fireEvent.click(screen.getByRole("button", { name: "Open" }));
  const input = screen.getByRole("textbox", { name: "Name" });
  fireEvent.change(input, { target: { value: "A" } });
  fireEvent.change(input, { target: { value: "Ab" } });
  expect(input).toHaveFocus();
  expect(input).toHaveValue("Ab");
});

test("test_escape_is_left_to_a_modal_dialog_on_top", () => {
  render(<Page />);
  fireEvent.click(screen.getByRole("button", { name: "Open" }));
  const modal = document.createElement("div");
  modal.setAttribute("data-modal", "true");
  document.body.appendChild(modal);
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.getByRole("dialog", { name: "Details" })).toBeInTheDocument();
  modal.remove();
});
