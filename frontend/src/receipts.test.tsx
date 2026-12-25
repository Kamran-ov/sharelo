import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";

import type { ExpenseRow, GroupDetail } from "./api";
import { ReceiptMark, ReceiptStorage, UploadNotices } from "./components/Receipts";
import { makeGroup, row, tree } from "./desktop/testkit";
import ExpensePanel from "./desktop/ExpensePanel";
import { chips, fromSearch, toSearch, apiParams } from "./lib/expenseFilters";
import { forgetUploads, sendReceipts } from "./lib/receiptUploads";
import Expenses from "./pages/Expenses";

const SMALL = new Blob(["small"], { type: "image/jpeg" });
vi.mock("./lib/receiptImage", async (real) => ({
  ...(await real<typeof import("./lib/receiptImage")>()),
  // The browser part (canvas) is covered by the e2e; here every picture is ready at once.
  prepareReceipt: vi.fn(async (f: File) => {
    if (f.name === "bad.txt") throw new Error("Only photos (JPEG, PNG, WebP) and PDF files can be added.");
    return { kind: f.name.endsWith(".pdf") ? "pdf" : "photo", blob: SMALL };
  }),
}));

interface Sent {
  method: string;
  path: string;
  body: unknown;
}
let sent: Sent[] = [];
let answers: { expense?: () => Response; receipt?: () => Response } = {};
let list: ExpenseRow[] = [];
const json = (body: unknown, status = 200) => new Response(status === 204 ? null : JSON.stringify(body), { status });
const refusal = (status: number, code: string, detail = code) => () => json({ code, detail }, status);
const group = makeGroup();

beforeEach(() => {
  sent = [];
  answers = {};
  list = [];
  localStorage.clear();
  document.cookie = "csrftoken=t";
  URL.createObjectURL = () => "blob:photo";
  URL.revokeObjectURL = () => undefined;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      const method = init?.method ?? "GET";
      if (method !== "GET") sent.push({ method, path, body: init?.body });
      if (path === "/categories/" || path.startsWith("/categories/?")) return json(tree);
      if (path.endsWith("/category-defaults/")) return json({});
      if (path.includes("/descriptions/")) return json([]);
      if (method === "POST" && path.endsWith("/expenses/")) return (answers.expense ?? (() => json(row({ id: 77, description: "Mercato" }), 201)))();
      if (method === "POST" && path.endsWith("/receipts/")) return (answers.receipt ?? (() => json({ id: "r-1", kind: "photo", bytes: 5, width: 1, height: 1 }, 201)))();
      if (method === "DELETE") return json(null, 204);
      if (path.includes("/expenses/")) return json({ count: list.length, page: 1, month_totals: {}, results: list });
      if (path.includes("/bank-rows/")) return json({ rows: [] });
      if (path.includes("/balances/")) return json({ currency: "EUR", nets: {}, transfers: [], members: [] });
      if (path === "/groups/1/") return json(group);
      if (path === "/groups/") return json([{ ...group, section: "main" }]);
      return json({});
    }),
  );
});
afterEach(() => act(() => forgetUploads()));

const qc = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });
const wrap = (ui: React.ReactNode) => render(<QueryClientProvider client={qc()}>{ui}</QueryClientProvider>);

function phone() {
  return wrap(
    <MemoryRouter initialEntries={["/g/1/expenses"]}>
      <UploadNotices />
      <Routes>
        <Route path="/g/:id" element={<Outlet context={group as GroupDetail} />}>
          <Route path="expenses" element={<Expenses />} />
        </Route>
      </Routes>
    </MemoryRouter>,
  );
}

const pick = (label: string, ...names: string[]) => fireEvent.change(screen.getByLabelText(label, { selector: "input" }), { target: { files: names.map((n) => new File(["x"], n)) } });
const uploads = () => sent.filter((s) => s.path.endsWith("/receipts/"));
const idOf = (s: Sent) => (s.body as FormData).get("upload_id");

async function openForm() {
  phone();
  const add = await screen.findByRole("button", { name: "Add expense" });
  await waitFor(() => expect(add).toBeEnabled());
  fireEvent.click(add);
  fireEvent.change(await screen.findByLabelText("Description"), { target: { value: "Mercato" } });
  fireEvent.change(screen.getByLabelText(/^Amount/), { target: { value: "12.50" } });
}

test("Save sends the expense first, then each file with an id of its own", async () => {
  await openForm();
  pick("Choose files", "a.jpg", "b.pdf");
  expect(await screen.findAllByTestId("receipt")).toHaveLength(2);
  expect(sent).toEqual([]);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(uploads()).toHaveLength(2));
  expect(sent.map((s) => s.path)).toEqual(["/groups/1/expenses/", "/groups/1/expenses/77/receipts/", "/groups/1/expenses/77/receipts/"]);
  const ids = uploads().map(idOf);
  expect(new Set(ids).size).toBe(2);
  for (const id of ids) expect(id).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
});

test("a refused Save keeps the files in the form, and nothing was uploaded", async () => {
  answers.expense = refusal(400, "invalid_request", "No.");
  await openForm();
  pick("Choose files", "a.jpg");
  await screen.findByTestId("receipt");
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText(/No\./)).toBeInTheDocument();
  expect(screen.getAllByTestId("receipt")).toHaveLength(1);
  expect(uploads()).toEqual([]);
  answers.expense = undefined;
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(uploads()).toHaveLength(1));
});

test("Save and add another sends the files and empties the form", async () => {
  await openForm();
  pick("Choose files", "a.jpg");
  await screen.findByTestId("receipt");
  fireEvent.click(screen.getByRole("button", { name: "Save and add another" }));
  await waitFor(() => expect(uploads()).toHaveLength(1));
  await waitFor(() => expect(screen.queryByTestId("receipt")).toBeNull());
  expect(screen.getByRole("dialog", { name: "New expense" })).toBeInTheDocument();
});

test("a sixth file is refused with a sentence, five stay", async () => {
  await openForm();
  pick("Choose files", "1.jpg", "2.jpg", "3.jpg", "4.jpg");
  pick("Choose files", "5.jpg", "6.jpg");
  expect(await screen.findAllByTestId("receipt")).toHaveLength(5);
  expect(screen.getAllByText(/5 receipts at most/).length).toBeGreaterThan(0);
  expect(screen.getByRole("button", { name: "Take photo" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Remove receipt 2" }));
  expect(screen.getAllByTestId("receipt")).toHaveLength(4);
  expect(screen.getByRole("button", { name: "Take photo" })).toBeEnabled();
});

test("a file that cannot be read says why and does not stay", async () => {
  await openForm();
  pick("Choose files", "bad.txt");
  expect(await screen.findByRole("alert")).toHaveTextContent("Only photos");
  expect(screen.queryByTestId("receipt")).toBeNull();
});

// ---- the queue ----

const target = { groupId: 1, expenseId: 77, description: "Mercato", refresh: async () => undefined };
const chosen = (id: string) => ({ uploadId: id, ready: Promise.resolve({ kind: "photo" as const, blob: SMALL }) });

test("Retry sends the same upload id again", async () => {
  answers.receipt = refusal(502, "network");
  wrap(<UploadNotices />);
  act(() => sendReceipts(target, [chosen("same")]));
  const notice = await screen.findByRole("alert");
  expect(notice).toHaveTextContent("Receipt for Mercato not saved. The upload did not get through.");
  answers.receipt = undefined;
  fireEvent.click(within(notice).getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
  expect(uploads().map(idOf)).toEqual(["same", "same"]);
});

test("one failed file does not hold up the next, and Discard ends it", async () => {
  let n = 0;
  answers.receipt = () => (++n === 1 ? json({ code: "x", detail: "x" }, 500) : json({ id: "r-2", kind: "photo", bytes: 5, width: 1, height: 1 }, 201));
  wrap(<UploadNotices />);
  act(() => sendReceipts(target, [chosen("one"), chosen("two")]));
  await waitFor(() => expect(uploads().map(idOf)).toEqual(["one", "two"]));
  fireEvent.click(await screen.findByRole("button", { name: "Discard" }));
  expect(screen.queryByRole("alert")).toBeNull();
  expect(uploads()).toHaveLength(2);
});

test("a refusal that would come again offers no Retry", async () => {
  answers.receipt = refusal(409, "too_many_receipts", "An expense can have 5 receipts at most.");
  wrap(<UploadNotices />);
  act(() => sendReceipts(target, [chosen("one")]));
  expect(await screen.findByRole("alert")).toHaveTextContent("An expense can have 5 receipts at most.");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

test("an expense that is gone takes its uploads with it, silently", async () => {
  answers.receipt = refusal(404, "not_found");
  wrap(<UploadNotices />);
  act(() => sendReceipts(target, [chosen("one")]));
  await waitFor(() => expect(uploads()).toHaveLength(1));
  await act(async () => undefined);
  expect(screen.queryByRole("alert")).toBeNull();
});

test("leaving the page asks only while something is on its way", async () => {
  let finish = () => undefined as void;
  const gate = new Promise<void>((r) => (finish = r));
  act(() => sendReceipts(target, [{ uploadId: "slow", ready: gate.then(() => ({ kind: "photo" as const, blob: SMALL })) }]));
  const leave = () => {
    const e = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(e);
    return e.defaultPrevented;
  };
  expect(leave()).toBe(true);
  await act(async () => finish());
  await waitFor(() => expect(leave()).toBe(false));
});

test("Undo stops what still waits for the expense", async () => {
  let finish = () => undefined as void;
  const gate = new Promise<void>((r) => (finish = r));
  await openForm();
  pick("Choose files", "a.jpg");
  await screen.findByTestId("receipt");
  const images = await import("./lib/receiptImage");
  vi.mocked(images.prepareReceipt).mockImplementationOnce(() => gate.then(() => ({ kind: "photo", blob: SMALL })));
  pick("Choose files", "slow.jpg");
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
  await waitFor(() => expect(sent.some((s) => s.method === "DELETE")).toBe(true));
  await act(async () => finish());
  expect(uploads().length).toBeLessThan(2);
});

// ---- the desktop panel ----

const stored = [
  { id: "p-1", kind: "photo" as const, bytes: 400_000, width: 10, height: 10 },
  { id: "d-1", kind: "pdf" as const, bytes: 1_200_000, width: null, height: null },
  { id: "p-2", kind: "photo" as const, bytes: 400_000, width: 10, height: 10 },
];

const panel = (editing?: ExpenseRow) =>
  wrap(
    <>
      <p data-testid="beside">list</p>
      <ExpensePanel group={group} tree={tree} defaults={{}} editing={editing} onSubmit={() => undefined} onClose={closed} />
    </>,
  );
const closed = vi.fn();

const give = (type: "paste" | "drop", at: Element, files: File[]) => {
  const e = new Event(type, { bubbles: true, cancelable: true });
  Object.assign(e, type === "paste" ? { clipboardData: { files } } : { dataTransfer: { files, types: files.length ? ["Files"] : ["text/plain"] } });
  act(() => void at.dispatchEvent(e));
  return e.defaultPrevented;
};

test("a pasted picture is added, pasted text goes into the field", async () => {
  panel();
  const field = screen.getByLabelText("Description");
  expect(give("paste", field, [])).toBe(false);
  expect(screen.queryByTestId("receipt")).toBeNull();
  expect(give("paste", field, [new File(["x"], "image.png")])).toBe(true);
  expect(await screen.findAllByTestId("receipt")).toHaveLength(1);
});

test("a file dropped on the panel is added; beside it nothing happens, and the page stays", async () => {
  panel();
  expect(give("drop", screen.getByTestId("beside"), [new File(["x"], "a.png")])).toBe(true);
  expect(screen.queryByTestId("receipt")).toBeNull();
  expect(give("drop", screen.getByTestId("side-panel"), [new File(["x"], "a.png")])).toBe(true);
  expect(await screen.findAllByTestId("receipt")).toHaveLength(1);
  expect(give("drop", screen.getByTestId("beside"), [])).toBe(false); // text: not ours
});

test("a stored receipt is removed after a question, without Save", async () => {
  panel(row({ receipts: stored }));
  expect(screen.getAllByTestId("receipt")).toHaveLength(3);
  fireEvent.click(screen.getByRole("button", { name: "Remove receipt 1" }));
  expect(sent).toEqual([]);
  fireEvent.click(screen.getByRole("button", { name: "Remove" }));
  await waitFor(() => expect(screen.getAllByTestId("receipt")).toHaveLength(2));
  expect(sent.map((s) => `${s.method} ${s.path}`)).toEqual(["DELETE /groups/1/expenses/5/receipts/p-1/"]);
});

test("a file added to a stored expense is sent at once and stays in the open form", async () => {
  panel(row({ receipts: stored }));
  pick("Add files", "c.jpg");
  await waitFor(() => expect(screen.getAllByTestId("receipt")).toHaveLength(4));
  expect(sent.map((s) => `${s.method} ${s.path}`)).toEqual(["POST /groups/1/expenses/5/receipts/"]);
});

test("an expense with several payers shows its receipts too", () => {
  panel(row({ receipts: stored, payers: [{ member: 1, paid_cents: 1 }, { member: 2, paid_cents: 1 }] }));
  expect(screen.getAllByTestId("receipt")).toHaveLength(3);
});

test("a PDF is a download; photos open full screen, one after the other, and Esc closes only the photo", async () => {
  closed.mockClear();
  panel(row({ receipts: stored }));
  expect(screen.getByRole("link", { name: "Download receipt 2" })).toHaveAttribute("href", "/api/groups/1/expenses/5/receipts/d-1/");
  fireEvent.click(screen.getByRole("button", { name: "Open receipt 3" }));
  const viewer = screen.getByTestId("receipt-viewer");
  expect(within(viewer).getByRole("img")).toHaveAttribute("src", "/api/groups/1/expenses/5/receipts/p-2/");
  expect(within(viewer).getByRole("link", { name: "Download" })).toHaveAttribute("href", "/api/groups/1/expenses/5/receipts/p-2/?download=1");
  expect(within(viewer).getByRole("button", { name: "Next photo" })).toBeDisabled();
  fireEvent.keyDown(document.body, { key: "ArrowLeft" });
  expect(within(viewer).getByRole("img")).toHaveAttribute("src", "/api/groups/1/expenses/5/receipts/p-1/");
  fireEvent.keyDown(document.body, { key: "Escape" });
  expect(screen.queryByTestId("receipt-viewer")).toBeNull();
  expect(closed).not.toHaveBeenCalled();
  fireEvent.keyDown(document.body, { key: "Escape" });
  expect(closed).toHaveBeenCalledTimes(1);
});

test("zoom has a floor and a ceiling, a wheel and buttons", () => {
  panel(row({ receipts: stored }));
  fireEvent.click(screen.getByRole("button", { name: "Open receipt 1" }));
  const img = () => within(screen.getByTestId("receipt-viewer")).getByRole("img");
  expect(img().dataset.scale).toBe("1.00");
  expect(screen.getByRole("button", { name: "Zoom out" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
  expect(img().dataset.scale).toBe("1.50");
  for (let i = 0; i < 20; i++) fireEvent.wheel(screen.getByTestId("receipt-stage"), { deltaY: -1 });
  expect(img().dataset.scale).toBe("8.00");
  for (let i = 0; i < 30; i++) fireEvent.wheel(screen.getByTestId("receipt-stage"), { deltaY: 1 });
  expect(img().dataset.scale).toBe("1.00");
});

// ---- lists, filter, settings ----

test("the paperclip stands only on rows with a receipt", () => {
  wrap(
    <>
      <ReceiptMark row={row({ id: 1, receipts: [] })} />
      <ReceiptMark row={row({ id: 2, receipts: stored })} />
    </>,
  );
  expect(screen.getAllByTestId("receipt-mark")).toHaveLength(1);
  expect(screen.getByText("3 receipts")).toBeInTheDocument();
});

test("the filter is receipt=1 in the page's address and has_receipt=1 for the API, with a chip", () => {
  const f = fromSearch(new URLSearchParams("receipt=1&q=taxi"));
  expect(f).toEqual({ q: "taxi", hasReceipt: true });
  expect(apiParams(f).toString()).toBe("q=taxi&has_receipt=1");
  expect(toSearch(f).toString()).toBe("q=taxi&receipt=1");
  const chip = chips(f, { category: () => undefined, payer: () => undefined }, "2026-12-25").find((c) => c.key === "receipt");
  expect(chip).toEqual({ key: "receipt", label: "Has receipt", remove: ["hasReceipt"] });
  expect(fromSearch(new URLSearchParams("receipt=0"))).toEqual({});
});

test("group settings say what the files take", () => {
  const { rerender } = render(<ReceiptStorage storage={{ files: 214, bytes: 96_000_000, deleted_bytes: 12_000_000 }} />);
  expect(screen.getByTestId("receipt-storage")).toHaveTextContent("Receipts: 214 files, 96 MB · 12 MB deleted, erased within 30 days");
  rerender(<ReceiptStorage storage={{ files: 0, bytes: 0, deleted_bytes: 0 }} />);
  expect(screen.getByTestId("receipt-storage")).toHaveTextContent(/^Receipts: 0 files$/);
});

