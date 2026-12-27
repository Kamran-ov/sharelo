import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useState, type ReactNode } from "react";

import { probe } from "../api";
import { useMe } from "../auth";
import { isOnline, noAnswer, onReturn, useOnline } from "../lib/connection";
import { shortDay, localToday } from "../lib/dates";
import { flush, isMine, onNotice, snapshot, start, useOutbox } from "../lib/outbox";
import { useAsOf } from "../lib/savedReads";
import { sendReceipts } from "../lib/receiptUploads";
import Icon from "./Icon";
import { useReceiptRefresh } from "./Receipts";
import Toast from "./Toast";

/** Ticket 073: what every page says and does about the connection. */

const LOOK_AGAIN_MS = 30_000;

export const NEEDS_INTERNET = "This needs internet.";
/** Why a button is off right now, or null. */
export const useNeedsInternet = (): string | null => (useOnline() ? null : NEEDS_INTERNET);

/** On top of a page where nothing works without the server. */
export function NeedsInternet({ what, className = "" }: { what: string; className?: string }) {
  if (useOnline()) return null;
  return (
    <p role="note" data-testid="needs-internet" className={`flex items-center gap-2 rounded-md bg-sunken px-4 py-3 text-sm ${className}`}>
      <Icon name="warning" size={18} />
      <span className="min-w-0 break-words">{what} needs internet.</span>
    </p>
  );
}

/** A page part that cannot work offline: its fields and buttons are off, what was typed stays. */
export function OnlineOnly({ what, children }: { what: string; children: ReactNode }) {
  const online = useOnline();
  return (
    <>
      <NeedsInternet what={what} className="mx-5 mt-4" />
      <fieldset disabled={!online} className="contents">
        {children}
      </fieldset>
    </>
  );
}

export function OfflineBar() {
  const { data: me } = useMe();
  if (useOnline()) return null;
  const signedIn = me && (me.authenticated || me.guest_memberships.length > 0);
  return (
    <p role="status" data-testid="offline-bar" className="bg-sunken px-4 py-2 text-center text-sm text-ink">
      No connection.{signedIn ? " You can add expenses; they are sent later." : ""}
    </p>
  );
}

const pad = (n: number) => String(n).padStart(2, "0");
/** "27 Dec, 14:05", by this device's clock. */
export function stamp(ms: number): string {
  const d = new Date(ms);
  return `${shortDay(localToday(d))}, ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** Under figures: when they were true, and what is not in them. `groupId` null = Home, so rows of every group. */
export function LastKnown({ reads, groupId, className = "" }: { reads: string[]; groupId: number | null; className?: string }) {
  const at = useAsOf(reads);
  const { data: me } = useMe();
  const waiting = useOutbox().rows.filter((r) => r.state !== "deleting" && isMine(r, me) && (groupId === null || r.groupId === groupId)).length;
  if (at === null && waiting === 0) return null;
  return (
    <div className={`space-y-0.5 px-1 text-sm text-muted ${className}`}>
      {at !== null && <p data-testid="as-of">As of {stamp(at)}</p>}
      {waiting > 0 && <p data-testid="not-counted">{waiting === 1 ? "1 waiting expense is" : `${waiting} waiting expenses are`} not counted here.</p>}
    </div>
  );
}

/** Watches the connection and sends what waits. Once, for the whole app. */
export function ConnectionWatch() {
  const qc = useQueryClient();
  const refreshReceipts = useReceiptRefresh();
  const [sent, setSent] = useState(0);
  const [note, setNote] = useState<string | null>(null);

  useEffect(() => {
    const look = () => {
      if (document.visibilityState === "hidden") return;
      if (!isOnline()) void probe();
      else if (snapshot().rows.length > 0) void flush();
    };
    const comeBack = onReturn(() => {
      void qc.invalidateQueries();
      void flush();
    });
    const stopNotices = onNotice((n) => {
      if (n.kind === "may-remain") return setNote(`The expense may already have been saved in ${n.groupName}. You can't check that any more; ask someone there.`);
      setSent((c) => c + 1);
      sendReceipts(
        { groupId: n.row.groupId, expenseId: n.expense.id, description: n.expense.description, refresh: refreshReceipts },
        n.row.files.map((f) => ({ uploadId: f.uploadId, ready: Promise.resolve(f.prepared) })),
      );
      void qc.invalidateQueries();
    });
    const lost = () => noAnswer();
    const found = () => void probe();
    window.addEventListener("offline", lost);
    window.addEventListener("online", found);
    document.addEventListener("visibilitychange", look);
    const timer = setInterval(look, LOOK_AGAIN_MS);
    void start().then(look);
    return () => {
      comeBack();
      stopNotices();
      window.removeEventListener("offline", lost);
      window.removeEventListener("online", found);
      document.removeEventListener("visibilitychange", look);
      clearInterval(timer);
    };
  }, [qc]);

  // Whoever signs in may have rows waiting here from a session that ended.
  const { data: me } = useMe();
  const who = me?.profile?.id ?? me?.guest_memberships.join();
  useEffect(() => {
    if (who && snapshot().rows.length > 0) void flush();
  }, [who]);

  const closeSent = useCallback(() => setSent(0), []);
  const closeNote = useCallback(() => setNote(null), []);
  if (note) return <Toast key={note} message={note} onDone={closeNote} />;
  if (sent > 0) return <Toast key={sent} message={sent === 1 ? "1 expense sent" : `${sent} expenses sent`} onDone={closeSent} />;
  return null;
}
