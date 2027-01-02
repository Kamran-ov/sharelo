import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState, type ReactNode } from "react";

import { api, type CategoryDefaults, type GroupDetail, type GroupSummary } from "../api";
import { hasAccess, useMe } from "../auth";
import ExpensePanel from "../desktop/ExpensePanel";
import SidePanel from "../desktop/ui/SidePanel";
import { useIsDesktop } from "../desktop/useIsDesktop";
import { isPickableLeaf, useCategories } from "../lib/categories";
import { useOnline } from "../lib/connection";
import { shortDay } from "../lib/dates";
import type { FormValues } from "../lib/expenseBody";
import { formatMoney, parseAmount } from "../lib/money";
import { dropChanges, flushShopping, mineOf, retryShoppingNow, useShoppingQueue, type WaitingChange } from "../lib/shoppingQueue";
import { dayIsFull, deleteRows, edit, flush, hold, isMine, mayBeThere, remove, useOutbox, written, type Waiting } from "../lib/outbox";
import type { SheetSubmit } from "../pages/expenseForm";
import ExpenseSheet from "../pages/ExpenseSheet";
import { useGroup } from "../pages/GroupShell";
import { errorText } from "../pages/useExpenseActions";
import Icon from "./Icon";
import { isIosSafari, isStandalone } from "./InstallHint";
import { stamp } from "./Offline";
import type { FormFile } from "./Receipts";
import Sheet from "./Sheet";
import { Button, Card, ErrorText, INPUT, List, ListRow, LoadFailure, LoadingBlock } from "./ui";

/** Ticket 073: the expenses that wait on this device, the same in both layouts. */

/** The add sheet on a phone, the side panel on a desktop. */
export function Frame({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const Box = useIsDesktop() ? SidePanel : Sheet;
  return (
    <Box title={title} onClose={onClose}>
      {children}
    </Box>
  );
}

const times = (n: number) => (n === 1 ? "once" : `${n} times`);

/** What is happening with a row, in words. A server that answers with errors is never shown as being offline. */
export function stateText(r: Waiting, busy: boolean): string {
  const trouble = r.tries > 0 && r.lastTry ? `the server answered with an error. Tried ${times(r.tries)}, last at ${stamp(r.lastTry).split(", ")[1]}.` : null;
  if (r.state === "refused") return `Not sent: ${r.reason?.text ?? "the server refused it"}`;
  if (r.state === "deleting") return trouble ? `Deleting… Not done yet: ${trouble}` : "Deleting…";
  if (busy) return "Sending…";
  if (dayIsFull(r)) return `Not sent yet: ${r.reason?.text} It waits here and is sent by itself.`;
  return r.state === "error" && trouble ? `Not sent yet: ${trouble}` : "Waiting to send";
}

function useMyRows(groupId?: number) {
  const { data: me } = useMe();
  const { rows, saving, busy } = useOutbox();
  return { busy, rows: rows.filter((r) => !saving.has(r.id) && isMine(r, me) && (groupId === undefined || r.groupId === groupId)) };
}

/** `groupId` left out = every group, with its name on the row. */
export function WaitingBlock({ groupId, className = "" }: { groupId?: number; className?: string }) {
  const { rows, busy } = useMyRows(groupId);
  const [open, setOpen] = useState<Waiting | null>(null);
  // 087: another tab may send the row while it is open here. The form stays with what was typed, and Save says so.
  const editor = open && <WaitingEditor key={open.id} row={rows.find((r) => r.id === open.id) ?? open} onClose={() => setOpen(null)} />;
  const hint = rows.some((r) => r.state === "waiting" && !busy.has(r.id));
  // One place in the tree for the editor, with and without rows: moving it would empty the form.
  return (
    <>
      {rows.length > 0 && (
        <section aria-label="Waiting to send" className={className}>
          <h2 className="px-1 pb-2 font-heading text-md font-semibold">{rows.every((r) => r.state === "refused") ? "Not sent" : "Waiting to send"}</h2>
          <List>
            {rows.map((r) => {
              const refused = r.state === "refused";
              return (
                <li key={r.id} data-testid="waiting-row" data-state={r.state}>
                  <button type="button" className={`w-full text-left ${refused ? "border-l-4 border-danger" : ""}`} disabled={busy.has(r.id) || r.state === "deleting"} onClick={() => setOpen(r)}>
                    <ListRow
                      icon={refused || r.state === "error" ? "warning" : "arrowUp"}
                      tile={refused ? "bg-danger-soft" : null}
                      title={r.values.description.trim()}
                      meta={
                        <>
                          {groupId === undefined && `${r.groupName} · `}
                          {shortDay(r.values.date)} · <span className={refused ? "font-semibold text-danger" : undefined}>{stateText(r, busy.has(r.id))}</span>
                          {r.filesLost && " Its receipts did not fit on this device; add them once it is sent."}
                        </>
                      }
                      right={
                        <span className="text-md font-medium tabular-nums">
                          {formatMoney(parseAmount(r.values.amountText) ?? 0)} {r.values.currency}
                        </span>
                      }
                    />
                  </button>
                </li>
              );
            })}
          </List>
          {hint && (
            <p className="px-1 pt-2 text-sm text-muted" data-testid="waiting-hint">
              Open Sharelo when you are online to send them.
              {isIosSafari(navigator.userAgent) && !isStandalone() && " Add Sharelo to your home screen, or open it within a week: an iPhone clears websites that are not used."}
            </p>
          )}
        </section>
      )}
      {editor}
      <LostShopping groupId={groupId} className={className} />
    </>
  );
}

const changes = (n: number) => (n === 1 ? "1 change" : `${n} changes`);

/** Ticket 093: changes to the list of a group this person is not in any more. */
function LostShopping({ groupId, className = "" }: { groupId?: number; className?: string }) {
  const { data: me } = useMe();
  const lost = new Map<number, WaitingChange[]>();
  for (const r of mineOf(useShoppingQueue().rows, me)) if (r.state === "lost" && (groupId === undefined || r.groupId === groupId)) lost.set(r.groupId, [...(lost.get(r.groupId) ?? []), r]);
  return [...lost.values()].map((rows) => (
    <div key={rows[0].groupId} className={className}>
      <Card className="space-y-2 border-danger" data-testid="lost-shopping">
        <p className="break-words text-sm">
          {rows[0].reason} {changes(rows.length)} to its shopping list {rows.length === 1 ? "was" : "were"} not sent.
        </p>
        <Button onClick={() => void dropChanges(rows.map((r) => r.id))}>Discard</Button>
      </Card>
    </div>
  ));
}

const MAYBE = (groupName: string) => `It may already have been saved in ${groupName}. You can't check that any more; ask someone there.`;

/** Edit, or Fix after a refusal. Without access to its group the expense goes into another one. */
function WaitingEditor({ row, onClose }: { row: Waiting; onClose: () => void }) {
  const noAccess = row.reason?.code === "no_access";
  const [picked, setPicked] = useState<number | null>(null);
  const groups = useQuery({ queryKey: ["groups"], queryFn: () => api<GroupSummary[]>("GET", "/groups/"), enabled: noAccess });
  useEffect(() => hold(row.id), [row.id]);
  const [failure, setFailure] = useState<string | null>(null);
  const choices = (groups.data ?? []).filter((g) => g.id !== row.groupId);
  const target = noAccess ? (picked ?? choices[0]?.id ?? null) : row.groupId;
  const notes = noAccess && (
    <div className="mb-4 space-y-3">
      <ErrorText>{stateText(row, false)}</ErrorText>
      {mayBeThere(row) && (
        <p role="note" className="rounded-md bg-sunken p-3 text-sm" data-testid="may-be-there">
          {MAYBE(row.groupName)}
        </p>
      )}
      {choices.length > 0 && (
        <label className="block">
          <span className="text-sm text-muted">Save it in another group</span>
          <select className={INPUT} aria-label="Group" value={target ?? ""} onChange={(e) => setPicked(Number(e.target.value))}>
            {choices.map((g) => (
              <option key={g.id} value={g.id}>
                {g.name}
              </option>
            ))}
          </select>
        </label>
      )}
    </div>
  );
  if (target === null)
    return (
      <Frame title="Waiting expense" onClose={onClose}>
        {notes}
        {groups.isError ? (
          <LoadFailure label="your groups" error={groups.error} retrying={groups.isFetching} onRetry={() => void groups.refetch()} />
        ) : groups.isPending && noAccess ? (
          <LoadingBlock label="your groups" />
        ) : (
          <Button
            variant="danger"
            onClick={() => void remove(row.id).then(onClose, (e: unknown) => setFailure(errorText(e)))}
          >
            Delete
          </Button>
        )}
        {failure && <ErrorText>{failure}</ErrorText>}
      </Frame>
    );
  return <EditorIn key={target} row={row} groupId={target} notes={notes || undefined} onClose={onClose} />;
}

/** Payer and split name people of the first group, so another group starts them new. */
function draftFor(row: Waiting, group: GroupDetail, usable: boolean): Partial<FormValues> {
  if (group.id === row.groupId) return row.values;
  const { amountText, currency, description, date, category } = row.values;
  return { amountText, currency, description, date, ...(usable ? { category } : {}) };
}

function EditorIn({ row, groupId, notes, onClose }: { row: Waiting; groupId: number; notes?: ReactNode; onClose: () => void }) {
  const desktop = useIsDesktop();
  const { data: me } = useMe();
  const group = useGroup(String(groupId));
  const tree = useCategories(groupId);
  const defaults = useQuery({ queryKey: ["defaults", groupId], queryFn: () => api<CategoryDefaults>("GET", `/groups/${groupId}/category-defaults/`) });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(notes ? null : row.state === "refused" || row.state === "error" ? stateText(row, false) : null);
  const files = useMemo(
    () => row.files.map((f): FormFile => ({ uploadId: f.uploadId, ready: Promise.resolve(f.prepared), prepared: { ...f.prepared, url: URL.createObjectURL(f.prepared.blob) } })),
    [],
  );
  const all = [group, tree, defaults];
  if (!group.data || !tree.data || !defaults.data) {
    const failed = all.find((q) => q.isError);
    return (
      <Frame title="Waiting expense" onClose={onClose}>
        {notes}
        {failed ? (
          <LoadFailure label="the form" error={failed.error} retrying={failed.isFetching} onRetry={() => all.forEach((q) => q.isError && void q.refetch())} />
        ) : (
          <LoadingBlock label="the form" />
        )}
      </Frame>
    );
  }
  const g = group.data;
  const save = async (s: SheetSubmit) => {
    setBusy(true);
    setError(null);
    try {
      await edit(row.id, written(g, me, s.values, s.body), s.files);
      onClose();
      return true;
    } catch (e) {
      setError(errorText(e));
      return false;
    } finally {
      setBusy(false);
    }
  };
  // 087: the form goes only when the device has taken the change.
  const discard = async () => {
    setBusy(true);
    setError(null);
    try {
      await remove(row.id);
      onClose();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  const Form = desktop ? ExpensePanel : ExpenseSheet;
  return (
    <Form
      group={g}
      tree={tree.data}
      defaults={defaults.data}
      waiting
      before={notes}
      draft={draftFor(row, g, isPickableLeaf(tree.data, row.values.category))}
      draftFiles={files}
      error={error}
      busy={busy}
      onSubmit={save}
      onDelete={() => void discard()}
      onClose={onClose}
    />
  );
}

/** On the groups page: what waits in all groups, also in one that is not listed any more. */
export function WaitingSummary() {
  const { rows } = useMyRows();
  const [open, setOpen] = useState(false);
  const refused = rows.filter((r) => r.state === "refused").length;
  const waiting = rows.length - refused;
  const allSent = rows.length === 0; // load-state: rows of this device, not of a query
  const text = [waiting > 0 && (waiting === 1 ? "1 expense waiting" : `${waiting} expenses waiting`), refused > 0 && (waiting > 0 ? `${refused} not sent` : refused === 1 ? "1 expense not sent" : `${refused} expenses not sent`)].filter(Boolean).join(", ");
  return (
    <>
      {rows.length > 0 && (
        <Button className={`w-full justify-between ${refused > 0 ? "border-danger" : ""}`} data-testid="waiting-summary" onClick={() => setOpen(true)}>
          <span className="flex items-center gap-2">
            <Icon name={refused > 0 ? "warning" : "arrowUp"} size={18} />
            {text}
          </span>
          <Icon name="chevronRight" size={18} />
        </Button>
      )}
      {open && (
        <Frame title="Waiting expenses" onClose={() => setOpen(false)}>
          {allSent && <p className="text-muted">Everything is sent.</p>}
          <WaitingBlock />
        </Frame>
      )}
      {!open && <LostShopping />}
      <OthersRows />
    </>
  );
}

/** 093: the same for changes to shopping lists, which hold no money and no reason to sign in again but the list itself. */
function OthersShopping() {
  const { data: me } = useMe();
  const { rows } = useShoppingQueue();
  const mine = new Set(mineOf(rows, me));
  const theirs = rows.filter((r) => !mine.has(r));
  const [sure, setSure] = useState(false);
  if (!me || theirs.length === 0) return null; // load-state: rows of this device, not of a query
  const one = theirs.length === 1;
  return (
    <Card variant="soft" className="space-y-2" role="region" aria-label="Shopping list changes on this device" data-testid="others-shopping">
      <p className="break-words text-sm">
        {changes(theirs.length)} to a shopping list {one ? "waits" : "wait"} on this device. Sign in with the account that made {one ? "it" : "them"} to send {one ? "it" : "them"}.
      </p>
      <Button variant="ghost" className="px-0 text-sm" onClick={() => (sure ? void dropChanges(theirs.map((r) => r.id)) : setSure(true))}>
        {sure ? "Delete for good" : one ? "Delete it" : "Delete them"}
      </Button>
    </Card>
  );
}

/** Expenses of a session that ended by itself. Whoever looks at this page sees a number, never what they are; a guest has
 *  no account to come back with, so theirs are written out. */
export function OthersRows() {
  return (
    <>
      <OthersExpenses />
      <OthersShopping />
    </>
  );
}

function OthersExpenses() {
  const { data: me } = useMe();
  const rows = useOutbox().rows.filter((r) => !isMine(r, me));
  const [sure, setSure] = useState(false);
  if (!me || rows.length === 0) return null; // load-state: rows of this device, not of a query
  const nobody = !hasAccess(me);
  const guests = nobody ? rows.filter((r) => r.owner === null) : [];
  const n = rows.length;
  return (
    <Card variant="soft" className="space-y-2" role="region" aria-label="Expenses on this device" data-testid="others-rows">
      <p className="break-words text-sm">
        {n === 1 ? "1 expense waits" : `${n} expenses wait`} on this device. {nobody ? "Sign in again to send" : "Sign in with the account that wrote"} {n === 1 ? "it" : "them"}
        {nobody ? "." : " to send " + (n === 1 ? "it." : "them.")}
      </p>
      {guests.length > 0 && (
        <ul className="list-disc space-y-1 pl-5 text-sm">
          {guests.map((r) => (
            <li key={r.id} className="break-words">
              {shortDay(r.values.date)} · {r.values.description} · {formatMoney(parseAmount(r.values.amountText) ?? 0)} {r.values.currency} ({r.groupName})
            </li>
          ))}
        </ul>
      )}
      {sure ? (
        <div role="alertdialog" aria-label="Confirm delete" className="flex flex-wrap gap-2">
          <Button onClick={() => setSure(false)}>Keep</Button>
          <Button variant="danger" onClick={() => void deleteRows(rows.map((r) => r.id))}>
            Delete for good
          </Button>
        </div>
      ) : (
        <Button variant="ghost" className="px-0 text-sm" onClick={() => setSure(true)}>
          {n === 1 ? "Delete it" : "Delete them"}
        </Button>
      )}
    </Card>
  );
}

/** Signing out empties the device, so it asks first when something is not sent. `signOut` runs at once when nothing is. */
export function useAskBeforeSignOut(signOut: () => void): { ask: () => void; question: ReactNode } {
  const { rows } = useOutbox();
  const online = useOnline();
  const [open, setOpen] = useState(false);
  const [sending, setSending] = useState(false);
  const shopping = useShoppingQueue().rows.length;
  const expenses = rows.length;
  const n = expenses + shopping;
  const what = [expenses > 0 && (expenses === 1 ? "1 expense" : `${expenses} expenses`), shopping > 0 && `${changes(shopping)} to shopping lists`].filter(Boolean).join(" and ");
  const sendNow = async () => {
    setSending(true);
    retryShoppingNow();
    await Promise.all([flush(true), flushShopping()]).catch(() => undefined);
    setSending(false);
  };
  const question = open && (
    <Frame title="Sign out" onClose={() => setOpen(false)}>
      <div className="space-y-4">
        <p className="break-words font-medium">{n === 0 ? "Everything here is sent." : `${what} ${n === 1 ? "is" : "are"} not sent yet. Signing out deletes ${n === 1 ? "it" : "them"}.`}</p>
        {!online && <ErrorText>Signing out and sending need internet.</ErrorText>}
        {n > 0 && (
          <Button variant="primary" className="w-full" disabled={!online || sending} onClick={() => void sendNow()}>
            {sending ? "Sending…" : "Send now"}
          </Button>
        )}
        <Button variant={n > 0 ? "danger" : "primary"} className="w-full" disabled={!online || sending} onClick={signOut}>
          {n === 0 ? "Sign out" : n === 1 ? "Sign out and delete it" : "Sign out and delete them"}
        </Button>
        <Button className="w-full" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
    </Frame>
  );
  return { ask: () => (n > 0 || !online ? setOpen(true) : signOut()), question };
}
