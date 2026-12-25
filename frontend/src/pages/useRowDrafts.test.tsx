import { QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";

import type { ReviewList, ReviewRow } from "../api";
import { client, mockApi, type Call } from "../desktop/testkit";
import { bankRowsKey } from "./useBankImport";
import { SAVE_AFTER_MS, useRowDrafts } from "./useRowDrafts";

// Ticket 064: the autosave of the bank review, without a page around it.

const suggestion = { category: 12, category_name: "Groceries", decision: "shared", preset: "equal", params: {}, basis: "none", rule: null, description: "Shop", times_used: 0, skip_reason: null };
const reviewRow = (id: number, over: Record<string, unknown> = {}) =>
  ({ id, direction: "out", suggestion, possibly_recorded: null, possibly_reimported: null, draft: null, flag_key: "", shop_key: "shop", ...over }) as unknown as ReviewRow;

let fail = false;

function setup(refused: { row: number; code: string; detail: string }[] = []) {
  document.cookie = "csrftoken=tok";
  const calls: Call[] = mockApi({
    "POST /groups/1/bank-rows/drafts": (c) => (fail ? { status: 500, json: { code: "server_error", detail: "The server is down" } } : { json: { saved: (c.body!.items as { row: number }[]).map((i) => i.row), refused } }),
  });
  const qc = client();
  qc.setQueryData([...bankRowsKey(1), "to_review"], { rows: [reviewRow(1), reviewRow(2)] });
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
  const hook = renderHook(() => useRowDrafts(1, false), { wrapper });
  const saves = () => calls.filter((c) => c.method === "POST").map((c) => c.body!.items);
  const cached = (id: number) => qc.getQueryData<ReviewList>([...bankRowsKey(1), "to_review"])!.rows.find((r) => r.id === id)!;
  return { ...hook, qc, saves, cached };
}

const wait = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

beforeEach(() => {
  fail = false;
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("test_quick_edits_become_one_request_with_changed_fields_only", async () => {
  const { result, saves, cached } = setup();
  act(() => result.current.update([reviewRow(1)], () => ({ description: "Pi" })));
  act(() => result.current.update([reviewRow(1)], () => ({ description: "Pizza" })));
  act(() => result.current.update([reviewRow(2)], () => ({ include: false })));
  expect(result.current.draftOf(reviewRow(1)).description).toBe("Pizza");
  await wait(SAVE_AFTER_MS - 1);
  expect(saves()).toEqual([]);
  await wait(1);
  expect(saves()).toEqual([[{ row: 1, description: "Pizza" }, { row: 2, include: false }]]);
  expect(result.current.save).toEqual({ state: "saved" });
  expect(cached(1).draft).toMatchObject({ description: "Pizza", category: null });
});

test("test_failed_save_is_shown_and_retry_sends_it", async () => {
  const { result, saves } = setup();
  fail = true;
  act(() => result.current.update([reviewRow(1)], () => ({ description: "Pizza" })));
  await wait(SAVE_AFTER_MS);
  expect(result.current.save).toEqual({ state: "error", error: "The server is down" });
  // The edit is still on the page.
  expect(result.current.draftOf(reviewRow(1)).description).toBe("Pizza");
  fail = false;
  await act(async () => void (await result.current.flush()));
  expect(saves()).toHaveLength(2);
  expect(saves()[1]).toEqual([{ row: 1, description: "Pizza" }]);
  expect(result.current.save).toEqual({ state: "saved" });
});

test("test_unsaved_edit_survives_a_refetch", async () => {
  const { result } = setup();
  act(() => result.current.update([reviewRow(1)], () => ({ description: "Pizza" })));
  // The refetched row still has an older saved draft: the edit on the page wins, field by field.
  const older = reviewRow(1, { draft: { include: false, category: null, description: "Old", decision: null, remember: null } });
  expect(result.current.draftOf(older)).toMatchObject({ description: "Pizza", include: false });
});

test("test_going_back_to_the_suggestion_clears_the_saved_field", async () => {
  const { result, saves } = setup();
  const saved = reviewRow(1, { draft: { include: null, category: null, description: "Old", decision: null, remember: null } });
  act(() => result.current.update([saved], () => ({ description: "Shop" })));
  expect(result.current.draftOf(saved).description).toBe("Shop");
  await wait(SAVE_AFTER_MS);
  expect(saves()).toEqual([[{ row: 1, description: null }]]);
});

test("test_leaving_flushes", async () => {
  const { result, unmount, saves, cached } = setup();
  act(() => result.current.update([reviewRow(1)], () => ({ description: "Pizza" })));
  unmount();
  await wait(0);
  expect(saves()).toEqual([[{ row: 1, description: "Pizza" }]]);
  expect(cached(1).draft).toMatchObject({ description: "Pizza" });
});

test("test_closing_the_page_sends_what_is_waiting", async () => {
  const { result, saves } = setup();
  act(() => result.current.update([reviewRow(1)], () => ({ description: "Pizza" })));
  act(() => void window.dispatchEvent(new Event("pagehide")));
  await wait(0);
  expect(saves()).toEqual([[{ row: 1, description: "Pizza" }]]);
  const init = (fetch as unknown as { mock: { calls: [string, RequestInit][] } }).mock.calls.at(-1)![1];
  expect(init.keepalive).toBe(true);
});

test("test_import_holds_the_autosave_and_saves_the_rest_after", async () => {
  const { result, saves } = setup();
  act(() => result.current.update([reviewRow(1), reviewRow(2)], () => ({ description: "Pizza" })));
  let finish = () => {};
  const importing = result.current.duringImport(async () => {
    await new Promise<void>((done) => (finish = done));
    result.current.forget([1]);
  });
  await wait(SAVE_AFTER_MS * 2);
  expect(saves()).toEqual([]);
  finish();
  await act(async () => void (await importing));
  await wait(SAVE_AFTER_MS);
  expect(saves()).toEqual([[{ row: 2, description: "Pizza" }]]);
});

test("test_a_row_decided_elsewhere_is_not_an_error_but_another_refusal_is", async () => {
  const quiet = setup([{ row: 1, code: "not_pending", detail: "" }]);
  act(() => quiet.result.current.update([reviewRow(1)], () => ({ description: "Pizza" })));
  await wait(SAVE_AFTER_MS);
  expect(quiet.result.current.save).toEqual({ state: "saved" });
  quiet.unmount();
  const loud = setup([{ row: 1, code: "money_in_row", detail: "" }]);
  act(() => loud.result.current.update([reviewRow(1)], () => ({ description: "Pizza" })));
  await wait(SAVE_AFTER_MS);
  expect(loud.result.current.save.state).toBe("error");
});

test("test_bulk_waits_for_edits_but_not_for_include", async () => {
  const { result, saves } = setup();
  const open = vi.fn();
  act(() => result.current.update([reviewRow(1)], () => ({ include: false })));
  act(() => result.current.beforeBulk(open));
  expect(open).toHaveBeenCalledTimes(1);
  expect(saves()).toEqual([]);
  act(() => result.current.update([reviewRow(1)], () => ({ description: "Pizza" })));
  act(() => result.current.beforeBulk(open));
  expect(open).toHaveBeenCalledTimes(1);
  await wait(0);
  expect(saves()).toHaveLength(1);
  expect(open).toHaveBeenCalledTimes(2);
});
