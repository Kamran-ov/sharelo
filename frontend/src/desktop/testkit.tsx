// Test helpers for the desktop tests (052). Not a test file: vitest only runs *.test.*.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";

import type { CategoryNode, ExpenseRow, GroupDetail } from "../api";
import { ROUTER_FUTURE } from "../lib/router";

export interface Call {
  method: string;
  path: string;
  body: Record<string, unknown> | null;
}

export type Routes = Record<string, (call: Call) => { status?: number; json?: unknown }>;

/** Routes `/api/...` to canned JSON (longest matching prefix wins); records every call. */
export function mockApi(routes: Routes): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      const call: Call = { method: init?.method ?? "GET", path, body: init?.body ? JSON.parse(init.body as string) : null };
      calls.push(call);
      const key = Object.keys(routes)
        .filter((k) => `${call.method} ${path}`.startsWith(k))
        .sort((a, b) => b.length - a.length)[0];
      const res = key ? routes[key](call) : { status: 404, json: { code: "not_found", detail: "no route" } };
      const status = res.status ?? 200;
      return new Response(status === 204 ? null : JSON.stringify(res.json ?? {}), { status });
    }),
  );
  return calls;
}

export const tree = [
  { id: 10, name: "Food and drink", children: [{ id: 11, name: "Dining out" }, { id: 12, name: "Groceries" }] },
  { id: 20, name: "Uncategorized", children: [{ id: 21, name: "General" }] },
] as unknown as CategoryNode[];

export function makeGroup(over: Partial<GroupDetail> = {}, names = ["Ann", "Bea"]): GroupDetail {
  return {
    id: 1,
    name: "Home",
    currency: "EUR",
    is_main: true,
    link_active: null,
    is_solo: names.length === 1,
    share_token: "tok",
    my_member_id: 1,
    members: names.map((n, i) => ({ id: i + 1, display_name: n, profile_id: i + 1, is_guest: false })),
    ...over,
  } as unknown as GroupDetail;
}

export const row = (over: Partial<ExpenseRow> = {}): ExpenseRow =>
  ({
    id: 5,
    description: "Rent",
    amount_cents: 4210,
    currency: "EUR",
    original_amount_cents: null,
    original_currency: null,
    rate_used: "1.00000000",
    date: "2026-10-01",
    category: 12,
    split_type: "equal",
    source: "manual",
    notes: "",
    payers: [{ member: 1, paid_cents: 4210 }],
    splits: [
      { member: 1, owed_cents: 2105 },
      { member: 2, owed_cents: 2105 },
    ],
    created_at: "",
    ...over,
  }) as ExpenseRow;

export function client(): QueryClient {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

export function renderWith(ui: ReactNode, path = "/") {
  document.cookie = "csrftoken=tok";
  const qc = client();
  return {
    qc,
    ...render(
      <QueryClientProvider client={qc}>
        <MemoryRouter future={ROUTER_FUTURE} initialEntries={[path]}>
          {ui}
        </MemoryRouter>
      </QueryClientProvider>,
    ),
  };
}
