// Ticket 072: the Export form on the pages: what it asks for, what it says, and what a failure does.
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { Outlet, Route, Routes } from "react-router-dom";

import ExportButton from "./components/ExportButton";
import DesktopExpenses from "./desktop/screens/DesktopExpenses";
import { resetWidth, setWidth } from "./desktop/testing";
import { makeGroup, renderWith, row, tree } from "./desktop/testkit";
import Expenses from "./pages/Expenses";

const SUMMARY = { count: 63, total_cents: 184020, our_share_cents: 92010 };
const refusal = () => new Response(JSON.stringify({ code: "export_too_large", detail: "Choose a shorter period." }), { status: 400 });
const file = (name = "sharelo-home-2026-12-27.xlsx") => new Response("data", { headers: { "Content-Disposition": `attachment; filename="${name}"` } });

let asked: string[];
let saved: string[];
let answer: () => Response;
const share = vi.fn();

function serve() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      const path = url.replace(/^\/api/, "");
      asked.push(path);
      if (path.includes("/export/")) return answer();
      const json = (body: unknown) => new Response(JSON.stringify(body));
      if (path.startsWith("/categories/")) return json(tree);
      if (path.includes("/bank-rows/")) return json({ rows: [], counts: {}, category_splits: {} });
      if (path.includes("/balances/")) return json({ currency: "EUR", members: [], transfers: [] });
      if (path.includes("/expenses/")) return json({ count: 63, page: 1, month_totals: {}, summary: SUMMARY, results: [row()] });
      return json({});
    }),
  );
}

const canShare = (on: boolean) => {
  Object.defineProperty(navigator, "share", { value: on ? share : undefined, configurable: true });
  Object.defineProperty(navigator, "canShare", { value: on ? () => true : undefined, configurable: true });
};

beforeEach(() => {
  asked = [];
  saved = [];
  answer = file;
  share.mockReset().mockResolvedValue(undefined);
  URL.createObjectURL = vi.fn(() => "blob:x");
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    saved.push(this.download);
  });
  serve();
});
afterEach(() => {
  cleanup();
  canShare(false);
  resetWidth();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const exports = () => asked.filter((p) => p.includes("/export/"));
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
/** The button inside the form, not the one that opened it. */
const submit = () => fireEvent.click(screen.getByTestId("export-form").querySelector("button:last-of-type.w-full") as HTMLElement);

function openList(width: number, element: JSX.Element, solo = false) {
  setWidth(width);
  const group = solo ? makeGroup({}, ["Ann"]) : makeGroup();
  renderWith(
    <Routes>
      <Route path="/g/1" element={<Outlet context={group} />}>
        <Route path="expenses" element={element} />
      </Route>
    </Routes>,
    "/g/1/expenses?q=market&sort=-amount&split_type=equal",
  );
}

test.each([
  ["phone", 390, <Expenses key="p" />],
  ["desktop", 1440, <DesktopExpenses key="d" />],
])("test_the_%s_list_and_its_file_are_the_same_question", async (_, width, element) => {
  openList(width, element);
  const button = await screen.findByRole("button", { name: "Export" });
  await waitFor(() => expect(button).toBeEnabled());
  fireEvent.click(button);
  expect(screen.getByTestId("export-what")).toHaveTextContent("63 expenses · 1,840.20 EUR, as listed");
  submit();
  await waitFor(() => expect(saved).toEqual(["sharelo-home-2026-12-27.xlsx"]));
  const list = new URL(asked.find((p) => p.startsWith("/groups/1/expenses/?"))!, "http://x").searchParams;
  const made = new URL(exports()[0], "http://x").searchParams;
  list.delete("page");
  made.delete("file");
  expect([...made]).toEqual([...list]);
  expect([...list]).toHaveLength(3);
  expect(screen.getByRole("status")).toHaveTextContent("Downloaded sharelo-home-2026-12-27.xlsx");
});

const SOURCE = { route: "/groups/1/expenses/", query: "" };

test("test_csv_offers_the_separator_and_payments_and_excel_does_not", async () => {
  renderWith(<ExportButton source={SOURCE} what="w" payments />, "/");
  press("Export");
  expect(screen.queryByRole("group", { name: "Separator" })).toBeNull();
  expect(screen.queryByRole("checkbox")).toBeNull();
  press("CSV");
  press(/^Semicolon/);
  fireEvent.click(screen.getByRole("checkbox", { name: /Include payments/ }));
  submit();
  await waitFor(() => expect(exports()).toEqual(["/groups/1/expenses/export/?file=csv&separator=semicolon&payments=1"]));
});

test("test_payments_are_offered_only_where_there_can_be_some", () => {
  renderWith(<ExportButton source={SOURCE} what="w" />, "/");
  press("Export");
  press("CSV");
  expect(screen.queryByRole("checkbox")).toBeNull();
});

test("test_a_refusal_is_said_in_the_form_and_the_next_try_works", async () => {
  answer = refusal;
  renderWith(<ExportButton source={SOURCE} what="w" />, "/");
  press("Export");
  submit();
  expect(await screen.findByText("Choose a shorter period.")).toBeInTheDocument();
  expect(saved).toEqual([]);
  answer = file;
  submit();
  await waitFor(() => expect(saved).toHaveLength(1));
  expect(screen.queryByTestId("export-form")).toBeNull();
});

test("test_an_answer_that_is_not_a_file_is_never_saved", async () => {
  answer = () => new Response("<html>sign in to the network</html>");
  renderWith(<ExportButton source={SOURCE} what="w" />, "/");
  press("Export");
  submit();
  expect(await screen.findByText("The answer is not a file")).toBeInTheDocument();
  expect(saved).toEqual([]);
});

test("test_the_phone_shares_and_a_cancelled_share_keeps_the_form", async () => {
  canShare(true);
  share.mockRejectedValueOnce(new DOMException("no", "AbortError"));
  renderWith(<ExportButton source={SOURCE} what="w" />, "/");
  press("Export");
  submit();
  await waitFor(() => expect(share).toHaveBeenCalledTimes(1));
  await waitFor(() => expect(screen.getByTestId("export-form")).toBeInTheDocument());
  submit();
  await waitFor(() => expect(screen.queryByTestId("export-form")).toBeNull());
  expect(share).toHaveBeenCalledTimes(2);
  expect(saved).toEqual([]);
});

test("test_the_desktop_downloads_even_where_it_could_share", async () => {
  canShare(true);
  setWidth(1440);
  renderWith(<ExportButton source={SOURCE} what="w" />, "/");
  press("Export");
  submit();
  await waitFor(() => expect(saved).toHaveLength(1));
  expect(share).not.toHaveBeenCalled();
});

test("test_an_empty_list_cannot_be_exported", () => {
  renderWith(<ExportButton source={SOURCE} what="w" disabled />, "/");
  expect(screen.getByRole("button", { name: "Export" })).toBeDisabled();
});
