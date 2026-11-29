import { fireEvent, render, screen } from "@testing-library/react";

import { ApiError } from "../api";
import { QueryState, type LoadableQuery } from "./ui";

function q<T>(over: Partial<LoadableQuery<T>>): LoadableQuery<T> {
  return { data: undefined, isPending: false, isError: false, isFetching: false, error: null, refetch: vi.fn(), ...over };
}

const show = (query: LoadableQuery<string[]>, also: LoadableQuery<unknown>[] = []) =>
  render(
    <QueryState query={query} also={also} label="things" empty={(d) => d.length === 0} emptyText={<p>Nothing here.</p>}>
      {(d) => <p>{d.join(",")}</p>}
    </QueryState>,
  );

test("test_pending_shows_a_busy_skeleton_not_the_empty_text", () => {
  show(q({ isPending: true }));
  expect(screen.getByLabelText("Loading things")).toHaveAttribute("aria-busy", "true");
  expect(screen.queryByText("Nothing here.")).toBeNull();
});

test("test_failure_shows_a_polite_notice_with_retry_not_the_empty_text", () => {
  const refetch = vi.fn();
  show(q({ isError: true, error: new ApiError(500, "server_error", "Internal"), refetch }));
  const notice = screen.getByRole("status");
  expect(notice).toHaveAttribute("aria-live", "polite");
  expect(notice).toHaveTextContent("Could not load things.");
  expect(notice).not.toHaveTextContent("Internal"); // a 5xx says nothing technical
  expect(screen.queryByText("Nothing here.")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(refetch).toHaveBeenCalledOnce();
});

test("test_a_4xx_failure_adds_the_server_detail", () => {
  show(q({ isError: true, error: new ApiError(400, "invalid_range", "from is after to") }));
  expect(screen.getByRole("status")).toHaveTextContent("from is after to");
});

test("test_retry_is_disabled_while_refetching", () => {
  show(q({ isError: true, isFetching: true, error: new ApiError(0, "network", "x") }));
  expect(screen.getByRole("button", { name: "Retrying…" })).toBeDisabled();
});

test("test_success_with_no_rows_shows_the_empty_text", () => {
  show(q({ data: [] }));
  expect(screen.getByText("Nothing here.")).toBeInTheDocument();
});

test("test_success_with_rows_shows_the_children", () => {
  show(q({ data: ["a", "b"] }));
  expect(screen.getByText("a,b")).toBeInTheDocument();
});

test("test_one_failed_query_of_several_fails_the_block_and_retry_refetches_only_it", () => {
  const ok = q<unknown>({ data: [1], refetch: vi.fn() });
  const bad = q<unknown>({ isError: true, error: new ApiError(503, "x", ""), refetch: vi.fn() });
  show(q({ data: ["a"] }), [ok, bad]);
  expect(screen.getByRole("status")).toHaveTextContent("Could not load things.");
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(bad.refetch).toHaveBeenCalledOnce();
  expect(ok.refetch).not.toHaveBeenCalled();
});

test("test_retry_also_refetches_failed_nested_queries_without_gating_the_block", () => {
  const nested = q<unknown>({ isError: true, error: new ApiError(500, "x", ""), refetch: vi.fn() });
  const fine = q<unknown>({ data: 1, refetch: vi.fn() });
  const main = q<string[]>({ isError: true, error: new ApiError(500, "x", ""), refetch: vi.fn() });
  render(
    <QueryState query={main} retryAlso={[nested, fine]} label="things">
      {(d) => <p>{d.join(",")}</p>}
    </QueryState>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(main.refetch).toHaveBeenCalledOnce();
  expect(nested.refetch).toHaveBeenCalledOnce();
  expect(fine.refetch).not.toHaveBeenCalled();
});
