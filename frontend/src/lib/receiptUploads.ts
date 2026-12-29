/**
 * Receipts on their way to the server (070). They outlive the form they were chosen in: the phone form closes at once, and a
 * failed upload stays here until somebody retries or discards it. One file at a time, in the order chosen.
 */
import { useMemo, useSyncExternalStore } from "react";

import { api, ApiError, type ExpenseRow, type Schemas } from "../api";
import { ReceiptFileError, type Prepared, type ReceiptKind } from "./receiptImage";
import { apiUrl } from "./demo";

export type Receipt = Schemas["ReceiptOut"];

/** A file in a form. `ready` settles once the photo is made smaller; Save never waits for it. */
export interface ChosenFile {
  /** Sent with the upload. The same id again is the same upload, so Retry never stores a file twice. */
  uploadId: string;
  ready: Promise<Prepared>;
}

export interface Target {
  groupId: number;
  expenseId: number;
  description: string;
  /** Reads the lists again once a file is there. */
  refresh: () => Promise<unknown>;
}

export interface Upload extends Target {
  uploadId: string;
  ready: Promise<Prepared>;
  state: "waiting" | "failed";
  error?: string;
  /** False when the server will say the same again. */
  retry?: boolean;
}

interface State {
  uploads: Upload[];
  /** Stored or removed here since the list was read: an open form shows them without a new read. */
  added: Record<number, Receipt[]>;
  removed: string[];
}

let state: State = { uploads: [], added: {}, removed: [] };
let sending = false;
const listeners = new Set<() => void>();

function put(next: Partial<State>) {
  state = { ...state, ...next };
  for (const l of listeners) l();
}

const change = (uploadId: string, patch: Partial<Upload>) => put({ uploads: state.uploads.map((u) => (u.uploadId === uploadId ? { ...u, ...patch } : u)) });
const drop = (uploadId: string) => put({ uploads: state.uploads.filter((u) => u.uploadId !== uploadId) });

function askBeforeLeaving(e: BeforeUnloadEvent) {
  if (state.uploads.some((u) => u.state === "waiting")) e.preventDefault();
}

export function sendReceipts(target: Target, files: ChosenFile[]): void {
  if (files.length === 0) return;
  window.addEventListener("beforeunload", askBeforeLeaving);
  put({ uploads: [...state.uploads, ...files.map((f): Upload => ({ ...target, ...f, state: "waiting" }))] });
  void run();
}

async function run() {
  if (sending) return;
  sending = true;
  try {
    for (let next = state.uploads.find((u) => u.state === "waiting"); next; next = state.uploads.find((u) => u.state === "waiting")) await send(next);
  } finally {
    sending = false;
  }
}

/** Refusals that sending the same file again cannot change. */
const FINAL = new Set([400, 403, 409, 413]);

async function send(u: Upload) {
  const here = () => state.uploads.some((x) => x.uploadId === u.uploadId);
  try {
    const { blob } = await u.ready;
    if (!here()) return; // undone or signed out meanwhile
    const body = new FormData();
    body.append("file", blob, "receipt");
    body.append("upload_id", u.uploadId);
    const stored = await api<Receipt>("POST", `/groups/${u.groupId}/expenses/${u.expenseId}/receipts/`, body);
    const wanted = here();
    drop(u.uploadId);
    if (!wanted) return;
    put({ added: { ...state.added, [u.expenseId]: [...(state.added[u.expenseId] ?? []), stored] } });
    void u.refresh();
  } catch (e) {
    if (e instanceof ReceiptFileError) return change(u.uploadId, { state: "failed", error: e.message, retry: false });
    // The expense was deleted or undone: there is nothing left to attach to.
    if (e instanceof ApiError && e.status === 404) return drop(u.uploadId);
    const status = e instanceof ApiError ? e.status : 0;
    const error = e instanceof ApiError && status !== 0 && status < 500 ? e.detail : status === 507 ? "There is no room for files on the server right now." : "The upload did not get through.";
    // 084: at the storage limit the same file fits later, when old receipts are erased or the operator helps.
    const later = e instanceof ApiError && e.code === "limit_receipts";
    change(u.uploadId, { state: "failed", error, retry: later || !FINAL.has(status) });
  }
}

export function retryUpload(uploadId: string): void {
  change(uploadId, { state: "waiting", error: undefined });
  void run();
}

export const discardUpload = drop;

/** Undo of an expense: whatever still waits for it is not sent. */
export function stopUploads(expenseId: number): void {
  put({ uploads: state.uploads.filter((u) => u.expenseId !== expenseId) });
}

/** Signing out: the next person on this device gets nothing of it. */
export function forgetUploads(): void {
  put({ uploads: [], added: {}, removed: [] });
}

export async function removeReceipt(groupId: number, expenseId: number, receipt: Receipt): Promise<void> {
  await api("DELETE", `/groups/${groupId}/expenses/${expenseId}/receipts/${receipt.id}/`);
  put({ removed: [...state.removed, receipt.id] });
}

const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => void listeners.delete(l);
};
const read = () => state;

export function useUploads(): Upload[] {
  return useSyncExternalStore(subscribe, read).uploads;
}

export type WithReceipts = Pick<ExpenseRow, "id"> & Partial<Pick<ExpenseRow, "receipts">>;

/** The expense's receipts as they are now: what the list said, with what was added and removed here since. */
export function useReceipts(row: WithReceipts): Receipt[] {
  const { added, removed } = useSyncExternalStore(subscribe, read);
  return useMemo(() => {
    const listed = row.receipts ?? [];
    const known = new Set(listed.map((r) => r.id));
    return [...listed, ...(added[row.id] ?? []).filter((r) => !known.has(r.id))].filter((r) => !removed.includes(r.id));
  }, [row, added, removed]);
}

export const receiptUrl = (groupId: number, expenseId: number, id: string, query = "") => apiUrl(`/groups/${groupId}/expenses/${expenseId}/receipts/${id}/${query}`);

export type { ReceiptKind };
