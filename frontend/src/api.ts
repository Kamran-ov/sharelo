import type { components } from "./api/types";

export type Schemas = components["schemas"];
export type Me = Schemas["Me"];
export type GroupListRow = Schemas["GroupListRow"];
/** The list-only columns of `GET groups/` (055 overview, 056 sections and filters). */
export type GroupListColumns =
  | "member_count"
  | "my_net_cents"
  | "last_activity"
  | "first_date"
  | "last_date"
  | "years"
  | "settled"
  | "has_my_personal"
  | "hidden_for_me"
  | "section";
/** The base fields of a group (no list columns): what most screens read from `GET groups/`. */
export type GroupSummary = Omit<GroupListRow, GroupListColumns>;
export type GroupKind = GroupListRow["kind"];
export type GroupSection = GroupListRow["section"];
export type GroupDetail = Schemas["GroupDetail"];
export type JoinPreview = Schemas["JoinPreview"];
export type JoinResult = Schemas["JoinResult"];
export type ExpensePage = Schemas["ExpensePage"];
export type ExpenseRow = ExpensePage["results"][number];
export type HomeExpensePage = Schemas["HomeExpensePage"];
export type HomeExpenseRow = HomeExpensePage["results"][number];
export type CategoryNode = Schemas["CategoryTree"];
export type CategoryLeaf = Schemas["SubCategory"];
export type MergePreview = Schemas["MergePreview"];
export type MergeResult = Schemas["MergeResult"];
export type RateOut = Schemas["RateOut"];
export type Balances = Schemas["Balances"];
export type Transfer = Balances["transfers"][number];
export type SettlementRow = Schemas["SettlementOut"];
export type ShareSummary = Schemas["ShareSummary"];
export type RuleOut = Schemas["RuleOut"];
export type RecurringStatus = Schemas["RecurringStatus"];
export type ReviewList = Schemas["ReviewList"];
export type ReviewRow = ReviewList["rows"][number];
export type Suggestion = Schemas["Suggestion"];
export type Resolved = Schemas["Resolved"];
export type BulkResult = Schemas["BulkResult"];
export type ShopRule = Schemas["ShopRule"];
export type MerchantMemory = Schemas["MerchantMemory"];
export type Described = Schemas["Described"];
export type BankUploadResult = Schemas["BankUploadResult"];
export type BankFormat = Schemas["BankFormat"];
export type BankMapping = Schemas["BankMapping"];
export type BankSniff = Schemas["BankSniff"];
export type BankPreview = Schemas["BankPreview"];
export type DraftsResult = Schemas["DraftsResult"];
export type OwnAccountName = Schemas["OwnAccountName"];
export type CategoryDefaults = Record<string, { preset: string; params: Record<string, unknown> }>;

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    readonly detail: string,
    /** Structured detail some errors carry (042: `{format: {id, name}, ...}`). */
    readonly data?: Record<string, unknown>,
  ) {
    super(detail || code);
  }
}

function csrfToken(): string | null {
  const match = document.cookie.split("; ").find((c) => c.startsWith("csrftoken="));
  return match ? decodeURIComponent(match.slice("csrftoken=".length)) : null;
}

async function send(method: string, path: string, body: unknown, token: string | null, extra?: Record<string, string>, keepalive = false) {
  const headers: Record<string, string> = { ...extra };
  const form = body instanceof FormData;
  // A FormData body sets its own multipart Content-Type with the boundary.
  if (body !== undefined && !form) headers["Content-Type"] = "application/json";
  if (method !== "GET" && token) headers["X-CSRFToken"] = token;
  try {
    return await fetch(`/api${path}`, {
      method,
      headers,
      credentials: "same-origin",
      // Lets a last save finish while the page is being closed (064).
      ...(keepalive ? { keepalive } : {}),
      body: body === undefined ? undefined : form ? body : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "network", "Cannot reach the server");
  }
}

/** `headers` carries per-request secrets (046: the Splitwise key) that must never be in a URL. */
export async function api<T>(method: string, path: string, body?: unknown, headers?: Record<string, string>, keepalive = false): Promise<T> {
  let token = csrfToken();
  if (method !== "GET" && token === null) {
    // GET /api/me is what sets the csrftoken cookie.
    await send("GET", "/me", undefined, null);
    token = csrfToken();
  }
  const res = await send(method, path, body, token, headers, keepalive);
  if (res.ok) return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
  throw await refusal(res);
}

/** A file the server makes (072), with the name it gave it. Fetched, not linked: a refusal is then
 *  an error on the page and never saved as if it were the file. */
export async function apiFile(path: string): Promise<{ blob: Blob; name: string }> {
  const res = await send("GET", path, undefined, null);
  if (!res.ok) throw await refusal(res);
  const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "")?.[1];
  if (!name) throw new ApiError(res.status, "network", "The answer is not a file");
  try {
    return { blob: await res.blob(), name };
  } catch {
    throw new ApiError(0, "network", "The connection was lost during the download");
  }
}

async function refusal(res: Response): Promise<ApiError> {
  let code = "network";
  let detail = res.statusText;
  let data: Record<string, unknown> | undefined;
  try {
    const err = (await res.json()) as { code?: string; detail?: string; data?: Record<string, unknown> };
    code = err.code ?? code;
    detail = err.detail ?? detail;
    data = err.data;
  } catch {
    // non-JSON error body (proxy error page): keep the generic network code
  }
  return new ApiError(res.status, code, detail, data);
}
export type SplitwiseCsvPreview = Schemas["SplitwiseCsvPreview"];
export type SplitwiseGroupList = Schemas["SplitwiseGroupList"];
export type SplitwiseGroupRow = Schemas["SplitwiseGroupRow"];
export type SplitwiseStats = Schemas["SplitwiseStats"];
export type SplitwiseApiPreview = Schemas["SplitwiseApiPreview"];
export type SplitwiseApiImportResult = Schemas["SplitwiseApiImportResult"];
export type SplitwiseCsvImportResult = Schemas["SplitwiseCsvImportResult"];
export type SplitwisePeople = Schemas["SplitwisePeople"];
