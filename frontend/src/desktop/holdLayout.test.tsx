// Ticket 088: everything a layout swap would throw away holds the layout while it is open, and lets go when it closes.
// A hold that stays is silent (the layout would never follow the window again), so each case checks both.
import { act, fireEvent, screen } from "@testing-library/react";
import { useState, type ReactNode } from "react";

import ReceiptViewer from "../components/ReceiptViewer";
import ReviewPrint from "../components/ReviewPrint";
import Sheet from "../components/Sheet";
import Toast from "../components/Toast";
import BankFormatEditor from "../pages/BankFormatEditor";
import { NewGroupSheet } from "../pages/Groups";
import DesktopSplitwiseApiImport from "./screens/DesktopSplitwiseApiImport";
import DesktopSplitwiseImport from "./screens/DesktopSplitwiseImport";
import { resetWidth, setWidth } from "./testing";
import { makeGroup, mockApi, renderWith } from "./testkit";
import Dialog from "./ui/Dialog";
import { EditableCell } from "./ui/EditableCell";
import SidePanel from "./ui/SidePanel";
import { layoutHolds, useIsDesktop } from "./useIsDesktop";

const nothing = () => {};
const model = { title: "2025", until: null, headline: "", compare: "", sections: [] };
const ME = { authenticated: true, profile: { id: 1, display_name: "Ann", email: "a@x.it", main_group_id: 1 }, guest_memberships: [], guest_refused: [] };

function Cell({ editing }: { editing: boolean }) {
  const edit = { kind: "text" as const, value: () => "Rent", save: async () => {}, label: () => "Description" };
  return (
    <EditableCell row={{}} edit={edit} editing={editing} onStart={nothing} onDone={nothing}>
      Rent
    </EditableCell>
  );
}

function Page({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(true);
  return (
    <>
      <p data-testid="layout">{useIsDesktop() ? "desktop" : "phone"}</p>
      <button onClick={() => setOpen(false)}>End</button>
      {open && children}
    </>
  );
}

const layout = () => screen.getByTestId("layout").textContent;
const settle = () => act(async () => {});

async function show(children: ReactNode) {
  setWidth(1440);
  mockApi({ "GET /me": () => ({ json: ME }), "GET /groups/": () => ({ json: [] }), "GET /splitwise/people/": () => ({ json: { accounts: [], remembered: [] } }) });
  renderWith(<Page>{children}</Page>);
  await settle();
}

afterEach(() => {
  resetWidth();
  vi.unstubAllGlobals();
});

test.each<[string, ReactNode]>([
  ["side panel", <SidePanel title="A" onClose={nothing}>a</SidePanel>],
  ["sheet", <Sheet title="A" onClose={nothing}>a</Sheet>],
  ["dialog", <Dialog title="A" onCancel={nothing} />],
  ["receipt viewer", <ReceiptViewer photos={[{ src: "a.jpg", label: "A" }] as never} start={0} onClose={nothing} />],
  ["new group form", <NewGroupSheet hasMainGroup onClose={nothing} />],
  ["print view", <ReviewPrint model={model} onDone={nothing} />],
  ["notice with Undo", <Toast message="Saved" onUndo={nothing} onDone={nothing} />],
  ["cell being edited", <Cell editing />],
  ["bank format editor", <BankFormatEditor mode={{ kind: "create" }} onSaved={nothing} onCancel={nothing} />],
])("test_the_layout_waits_for_an_open_%s_and_follows_after_it", async (_, holder) => {
  vi.stubGlobal("print", nothing);
  await show(holder);
  setWidth(960);
  expect(layout()).toBe("desktop");
  fireEvent.click(screen.getByText("End"));
  await settle();
  expect(layoutHolds()).toBe(0);
  expect(layout()).toBe("phone");
});

test.each<[string, ReactNode]>([
  ["notice without Undo", <Toast message="Copied" onDone={nothing} />],
  ["cell that is only shown", <Cell editing={false} />],
  ["Splitwise import without a key", <DesktopSplitwiseApiImport />],
  ["CSV import without a file", <DesktopSplitwiseImport group={makeGroup()} />],
])("test_the_layout_does_not_wait_for_a_%s", async (_, idle) => {
  await show(idle);
  expect(layoutHolds()).toBe(0);
  setWidth(960);
  expect(layout()).toBe("phone");
  await settle();
});

test("test_splitwise_import_holds_from_the_key_until_it_is_left", async () => {
  await show(<DesktopSplitwiseApiImport />);
  fireEvent.change(screen.getByTestId("sw-key"), { target: { value: "k" } });
  setWidth(960);
  expect(layout()).toBe("desktop");
  fireEvent.click(screen.getByText("End"));
  await settle();
  expect(layoutHolds()).toBe(0);
  expect(layout()).toBe("phone");
});

test("test_csv_import_holds_from_the_file_until_it_is_left", async () => {
  await show(<DesktopSplitwiseImport group={makeGroup()} />);
  // The upload itself is not the subject: the shared mock cannot read a form.
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ code: "bad_file", detail: "Not a Splitwise file" }), { status: 400 })));
  fireEvent.change(screen.getByTestId("splitwise-file"), { target: { files: [new File(["x"], "s.csv")] } });
  await settle();
  setWidth(960);
  expect(layout()).toBe("desktop");
  fireEvent.click(screen.getByText("End"));
  await settle();
  expect(layoutHolds()).toBe(0);
  expect(layout()).toBe("phone");
});
