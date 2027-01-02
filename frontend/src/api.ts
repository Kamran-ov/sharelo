import type { components } from "./api/types";
import { isNoConnection, noAnswer, serverAnswered } from "./lib/connection";
import { device, MAX_READ_AGE_MS, type DeviceStore } from "./lib/deviceStore";
import { isKept, isMe, noteAnswer, noteMe } from "./lib/savedReads";
import { apiUrl, demoEnded } from "./lib/demo";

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

interface SendOptions {
  headers?: Record<string, string>;
  /** Lets a last save finish while the page is being closed (064). */
  keepalive?: boolean;
  signal?: AbortSignal;
}

async function send(method: string, path: string, body: unknown, token: string | null, { headers: extra, keepalive, signal }: SendOptions = {}) {
  const headers: Record<string, string> = { ...extra };
  const form = body instanceof FormData;
  // A FormData body sets its own multipart Content-Type with the boundary.
  if (body !== undefined && !form) headers["Content-Type"] = "application/json";
  if (method !== "GET" && token) headers["X-CSRFToken"] = token;
  try {
    return await fetch(apiUrl(path), {
      method,
      headers,
      credentials: "same-origin",
      ...(keepalive ? { keepalive } : {}),
      ...(signal ? { signal } : {}),
      body: body === undefined ? undefined : form ? body : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "network", method === "GET" ? "Cannot reach the server" : "Cannot reach the server. This needs internet.");
  }
}

/** The connection can still break while the body arrives. */
async function whole<T>(res: Response): Promise<T> {
  try {
    return (await res.json()) as T;
  } catch {
    throw new ApiError(0, "network", "Cannot reach the server");
  }
}

/** Does the server answer at all? Sets the state every page reads (`useOnline`). */
export async function probe(): Promise<void> {
  await fresh("GET", "/health", undefined, { signal: AbortSignal.timeout(PATIENCE_MS) }).catch(() => undefined);
}

/** One request and its answer, with nothing saved and nothing read from the device. */
export async function fresh<T>(method: string, path: string, body?: unknown, options: SendOptions = {}): Promise<T> {
  try {
    let token = csrfToken();
    if (method !== "GET" && token === null) {
      // GET /api/me is what sets the csrftoken cookie.
      await send("GET", "/me", undefined, null, { signal: options.signal });
      token = csrfToken();
    }
    const res = await send(method, path, body, token, options);
    if (!res.ok) throw await refusal(res);
    const answer = res.status === 204 ? (undefined as T) : await whole<T>(res);
    serverAnswered();
    if (isMe(answer)) await noteMe(answer).catch(() => undefined);
    return answer;
  } catch (e) {
    if (!(e instanceof ApiError)) throw e;
    // Slow is not offline: `readKept` stopped waiting by itself and asks separately.
    if (options.signal?.reason === PATIENCE) void probe();
    else if (isNoConnection(e.status, e.code)) noAnswer();
    else serverAnswered();
    throw e;
  }
}

/** One bar of signal must not mean an endless "Loading…" when the device has an answer (073). */
export const PATIENCE_MS = 10_000;
const PATIENCE = "patience";

/**
 * GET an address that stays on the device: the server's answer when there is one, else the saved one. Online nobody
 * ever gets the saved one first, so no page shows old figures for a moment.
 */
async function readKept<T>(store: DeviceStore, path: string): Promise<T> {
  // Asked before the request: a sign-out in between then keeps this answer from being written.
  const epoch = store.epoch().catch(() => null);
  const saved = store.read(path).catch(() => undefined);
  const stop = new AbortController();
  const timer = setTimeout(() => void saved.then((s) => s && stop.abort(PATIENCE)), PATIENCE_MS);
  try {
    const body = await fresh<T>("GET", path, undefined, { signal: stop.signal });
    const at = Date.now();
    noteAnswer(path, at, false);
    const n = await epoch;
    if (n !== null) void store.saveRead({ path, body, at }, n).catch(() => undefined);
    return body;
  } catch (e) {
    if (!(e instanceof ApiError) || !isNoConnection(e.status, e.code)) throw e;
    const kept = await saved;
    if (!kept || Date.now() - kept.at > MAX_READ_AGE_MS) throw new ApiError(0, "network", "Not loaded on this device yet. It needs internet.");
    noteAnswer(path, kept.at, true);
    return kept.body as T;
  } finally {
    clearTimeout(timer);
  }
}

/** `headers` carries per-request secrets (046: the Splitwise key) that must never be in a URL. */
export async function api<T>(method: string, path: string, body?: unknown, headers?: Record<string, string>, keepalive = false): Promise<T> {
  const store = method === "GET" && isKept(path) ? device() : null;
  return store ? readKept<T>(store, path) : fresh<T>(method, path, body, { headers, keepalive });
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
    if (code === "demo_ended") demoEnded();
    detail = err.detail ?? detail;
    // 084, 095: whole sentences for the person; the server puts the code in front of every detail.
    if (/^(limit_\w+|email_not_confirmed|account_blocked|demo_\w+|ai_\w+|only_photos|receipt_too_long|pantry_(off|full))$/.test(code)) detail = detail.replace(`${code}: `, "");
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
export type SignUpResult = Schemas["SignUpResult"];
