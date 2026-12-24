// Ticket 064: the choices made in the bank review, saved on the server as they are made. Phone and
// desktop share this hook. What a row shows = suggestion ← saved draft ← change not saved yet.
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";

import { api, type DraftsResult, type ReviewList, type ReviewRow } from "../api";
import { applyChanges, changeToSave, draftFromSuggestion, draftItem, refusalText, type Draft, type DraftChange } from "../lib/bankImport";
import { bankRowsKey, errorText } from "./useBankImport";

export const SAVE_AFTER_MS = 600;
/** The server takes 500 per request; smaller chunks also fit a request sent while leaving. */
const CHUNK = 200;

export type SaveState = { state: "idle" | "saving" | "saved" } | { state: "error"; error: string };
type Changes = Record<number, { row: ReviewRow; change: DraftChange }>;

/** Merge a saved change into a row's draft as the server does: null clears, all clear = no draft. */
function savedDraft(row: ReviewRow, change: DraftChange): ReviewRow {
  const next = { include: null, category: null, description: null, decision: null, remember: null, ...row.draft, ...change };
  const empty = Object.values(next).every((v) => v === null);
  return { ...row, draft: empty ? null : (next as ReviewRow["draft"]) };
}

export function useRowDrafts(groupId: number, solo: boolean) {
  const qc = useQueryClient();
  const [unsaved, setUnsaved] = useState<Changes>({});
  const [save, setSave] = useState<SaveState>({ state: "idle" });
  // The timers and the leave handler read the newest values, not those of the render that made them.
  const waiting = useRef<Changes>({});
  const running = useRef<Promise<void> | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const paused = useRef(false);
  const alive = useRef(true);

  const put = useCallback((next: Changes) => {
    waiting.current = next;
    if (alive.current) setUnsaved(next);
  }, []);

  /** Write what was saved into every loaded list, so nothing flickers back before the refetch. */
  const intoCache = useCallback(
    async (sent: Changes) => {
      await qc.cancelQueries({ queryKey: bankRowsKey(groupId) });
      qc.setQueriesData<ReviewList>({ queryKey: bankRowsKey(groupId) }, (list) => (list ? { ...list, rows: list.rows.map((r) => (sent[r.id] ? savedDraft(r, sent[r.id].change) : r)) } : list));
    },
    [qc, groupId],
  );

  const send = useCallback(
    async (batch: Changes, keepalive = false): Promise<DraftsResult["refused"]> => {
      const refused: DraftsResult["refused"] = [];
      const items = Object.values(batch).map(({ row, change }) => draftItem(row, change));
      for (let i = 0; i < items.length; i += CHUNK) {
        const res = await api<DraftsResult>("POST", `/groups/${groupId}/bank-rows/drafts`, { items: items.slice(i, i + CHUNK) }, undefined, keepalive);
        // A row decided meanwhile needs its choices no longer; anything else must be said.
        refused.push(...(res.refused ?? []).filter((r) => r.code !== "not_pending" && r.code !== "not_found"));
      }
      return refused;
    },
    [groupId],
  );

  /** Save everything waiting now. Resolves once nothing is left or a save failed. */
  const flush = useCallback(async (keepalive = false): Promise<boolean> => {
    window.clearTimeout(timer.current);
    if (running.current) await running.current;
    const batch = waiting.current;
    if (Object.keys(batch).length === 0) return true;
    let ok = false;
    const run = async () => {
      if (alive.current) setSave({ state: "saving" });
      try {
        const refused = await send(batch, keepalive);
        await intoCache(batch);
        // Keep only what changed again while this request was on its way.
        put(Object.fromEntries(Object.entries(waiting.current).filter(([id, c]) => batch[Number(id)] !== c)));
        ok = true;
        if (alive.current) setSave(refused.length ? { state: "error", error: refusalText(refused[0].code) } : { state: "saved" });
        // Counts and "Accept from your rules" depend on which rows were edited.
        void qc.invalidateQueries({ queryKey: bankRowsKey(groupId) });
      } catch (e) {
        // The changes stay on the page and in the queue: Retry, or the next edit, sends them again.
        if (alive.current) setSave({ state: "error", error: errorText(e) });
      }
    };
    running.current = run();
    await running.current;
    running.current = null;
    return ok;
  }, [send, intoCache, put, qc, groupId]);

  const schedule = useCallback(() => {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      if (!paused.current) void flush();
    }, SAVE_AFTER_MS);
  }, [flush]);

  const draftOf = (row: ReviewRow): Draft => applyChanges(shownWithout(row, unsaved[row.id]?.change, solo), unsaved[row.id]?.change);

  const update = (rows: ReviewRow[], patch: (d: Draft) => Partial<Draft>) => {
    const next = { ...waiting.current };
    let changed = false;
    for (const row of rows) {
      if (!row.suggestion) continue;
      const change = changeToSave(row, patch(draftOf(row)), solo);
      if (Object.keys(change).length === 0) continue;
      next[row.id] = { row, change: { ...next[row.id]?.change, ...change } };
      changed = true;
    }
    if (!changed) return;
    put(next);
    schedule();
  };

  /** Decided rows need no draft: the server dropped it with the decision. */
  const forget = (ids: number[]) => {
    const gone = new Set(ids);
    put(Object.fromEntries(Object.entries(waiting.current).filter(([id]) => !gone.has(Number(id)))));
  };

  /**
   * "Accept from your rules" uses the suggestions, and the server leaves edited rows out: edits
   * must be there first. Include alone is not an edit (062), so it does not hold the button.
   */
  const beforeBulk = (open: () => void) => {
    const edits = Object.values(waiting.current).some(({ change }) => Object.keys(change).some((k) => k !== "include"));
    if (!edits) return open();
    void flush().then((saved) => saved && open());
  };

  /** Hold the autosave while an Import sends the rows as shown; what is left is saved after it. */
  const duringImport = async <T>(work: () => Promise<T>): Promise<T> => {
    paused.current = true;
    if (running.current) await running.current;
    try {
      return await work();
    } finally {
      paused.current = false;
      if (Object.keys(waiting.current).length > 0) schedule();
    }
  };

  useEffect(() => {
    alive.current = true;
    const leave = () => {
      window.clearTimeout(timer.current);
      const batch = waiting.current;
      if (Object.keys(batch).length === 0 || paused.current) return;
      void send(batch, true).catch(() => undefined); // the page is going: nobody is left to tell
    };
    const hidden = () => {
      if (document.visibilityState === "hidden" && !paused.current) void flush(true);
    };
    window.addEventListener("pagehide", leave);
    document.addEventListener("visibilitychange", hidden);
    return () => {
      window.removeEventListener("pagehide", leave);
      document.removeEventListener("visibilitychange", hidden);
      alive.current = false;
      const batch = waiting.current;
      window.clearTimeout(timer.current);
      if (Object.keys(batch).length === 0) return;
      // Leaving inside the app: show the choices at once if the person comes back.
      void intoCache(batch).then(() => send(batch, true)).catch(() => qc.invalidateQueries({ queryKey: bankRowsKey(groupId) }));
    };
  }, [send, flush, intoCache, qc, groupId]);

  return { draftOf, update, forget, flush, beforeBulk, duringImport, save };
}

/** The saved row without the fields an unsaved change resets to "as suggested" (null). */
function shownWithout(row: ReviewRow, change: DraftChange | undefined, solo: boolean): Draft {
  const saved: DraftChange = { ...row.draft };
  for (const [k, v] of Object.entries(change ?? {})) if (v === null) delete saved[k as keyof DraftChange];
  return applyChanges(draftFromSuggestion(row, solo)!, saved);
}
