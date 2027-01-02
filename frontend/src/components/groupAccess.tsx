// Ticket 067: who can still open a group. "Replace link" and "End access", shared by both
// settings layouts; the confirm around them is a Sheet on the phone and a Dialog on the desktop.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { api, ApiError, type GroupDetail } from "../api";
import { useMe } from "../auth";
import { groupKey } from "../pages/GroupShell";
import { errorText } from "../lib/account";
import { device } from "../lib/deviceStore";
import { forgetGroup } from "../lib/lastGroup";
import { formatMoney } from "../lib/money";
import { isMine, useOutbox } from "../lib/outbox";
import { mineOf, useShoppingQueue } from "../lib/shoppingQueue";
import Sheet from "./Sheet";
import { Button, ErrorText } from "./ui";

export type GroupMember = GroupDetail["members"][number];

export const REPLACE_LINK_TITLE = "Replace the share link?";
export const REPLACE_LINK_TEXT = "The old link stops working. People already in the group stay.";
export const endAccessTitle = (name: string) => `End ${name}'s access?`;
export const endAccessText = (name: string) =>
  `${name} will no longer see this group. Their name, expenses and balance stay. The share link changes too, so send the new one to anyone you still want to invite.`;

export const restoreTitle = (name: string) => `Give ${name} access again?`;
export const restoreText = (name: string) =>
  `${name} can take this name again with the share link, with the same expenses and balance. Until then, anyone with the link can take it. New equal splits include ${name} from now on.`;

export const leaveTitle = (group: string) => `Leave ${group}?`;
export const LEAVE_TEXT =
  "You will no longer see this group. Your name, expenses and balance stay for the others. Recurring expenses you pay are paused, and bank rows you have not reviewed are skipped.";
export const LEAVE_HOME_TEXT = "This is your main group: Home stays empty until you choose another one.";
export const openBalanceText = (net: number, currency: string) =>
  `${net < 0 ? "You still owe" : "You are still owed"} ${formatMoney(Math.abs(net))} ${currency}. The balance stays in the group and can still be settled.`;
export const LAST_ACCOUNT_TEXT = "Nobody else in this group has an account, so nobody could open or manage it after you. You can hide it in your groups list once it is settled.";
export const LAST_ACCOUNT_GUEST_TEXT = "Nobody else in this group has an account. You can sign out instead: your name is then free for whoever has the link.";

/** One pending question at a time (067; giving access back and leaving since 076). */
export type AccessQuestion = { kind: "link" } | { kind: "end"; member: GroupMember } | { kind: "restore"; member: GroupMember } | { kind: "leave"; net?: number };

function wording(q: AccessQuestion | null, group: GroupDetail): { title: string; text: string; label: string; danger: boolean } {
  switch (q?.kind) {
    case "end":
      return { title: endAccessTitle(q.member.display_name), text: endAccessText(q.member.display_name), label: "End access", danger: true };
    case "restore":
      return { title: restoreTitle(q.member.display_name), text: restoreText(q.member.display_name), label: "Give access again", danger: false };
    case "leave": {
      const text = [q.net === undefined ? "" : openBalanceText(q.net, group.currency), LEAVE_TEXT, group.is_main ? LEAVE_HOME_TEXT : ""].filter(Boolean).join(" ");
      return { title: leaveTitle(group.name), text, label: q.net === undefined ? "Leave group" : "Leave anyway", danger: true };
    }
    default:
      return { title: REPLACE_LINK_TITLE, text: REPLACE_LINK_TEXT, label: "Replace link", danger: true };
  }
}

export function useGroupAccess(group: GroupDetail) {
  const qc = useQueryClient();
  const [question, setQuestion] = useState<AccessQuestion | null>(null);
  const key = groupKey(String(group.id));
  const navigate = useNavigate();
  const { rows } = useOutbox();
  const { data: me } = useMe();
  const waiting = rows.filter((r) => r.groupId === group.id && isMine(r, me)).length;
  const shopping = mineOf(useShoppingQueue().rows, me).filter((r) => r.groupId === group.id).length;
  const act = useMutation({
    mutationFn: async (q: AccessQuestion): Promise<GroupDetail | null> => {
      if (q.kind === "leave") {
        await api("POST", `/groups/${group.id}/leave`, { accept_open_balance: q.net !== undefined });
        return null;
      }
      if (q.kind === "restore") return api<GroupDetail>("POST", `/groups/${group.id}/members/${q.member.id}/restore-access`);
      if (q.kind === "end") return api<GroupDetail>("POST", `/groups/${group.id}/members/${q.member.id}/end-access`);
      const { share_token } = await api<{ share_token: string }>("POST", `/groups/${group.id}/share-link`);
      return { ...(qc.getQueryData<GroupDetail>(key) ?? group), share_token };
    },
    onSuccess: async (next) => {
      if (next === null) {
        // Nothing of the group stays: not in this tab, not on the device (073).
        forgetGroup();
        await device()?.eraseReads().catch(() => undefined);
        navigate("/groups", { replace: true });
        qc.removeQueries({ queryKey: key });
        void qc.invalidateQueries();
        return;
      }
      qc.setQueryData(key, next);
      void qc.invalidateQueries({ queryKey: ["rules", group.id] });
      setQuestion(null);
    },
    onError: (e) => {
      // The server read the balance under its lock; the same question comes again with the amount.
      if (e instanceof ApiError && e.code === "open_balance") {
        act.reset();
        setQuestion({ kind: "leave", net: (e.data as { net_cents: number }).net_cents });
      }
    },
  });
  const iAmGuest = group.members.find((m) => m.id === group.my_member_id)?.is_guest ?? false;
  const ask = (q: AccessQuestion | null) => {
    act.reset();
    setQuestion(q);
  };
  return {
    question,
    ask,
    confirm: () => question && act.mutate(question),
    busy: act.isPending,
    error: !act.isError ? null : act.error instanceof ApiError && act.error.code === "last_account" ? (iAmGuest ? LAST_ACCOUNT_GUEST_TEXT : LAST_ACCOUNT_TEXT) : errorText(act.error),
    ...wording(question, group),
    /** 076: leaving waits until everything written here is sent; the server would refuse it afterwards. */
    leaveBlocked:
      waiting > 0
        ? `${waiting === 1 ? "1 expense is" : `${waiting} expenses are`} waiting to be sent. Send or delete ${waiting === 1 ? "it" : "them"} first.`
        : shopping > 0
          ? `${shopping === 1 ? "1 change" : `${shopping} changes`} to the shopping list ${shopping === 1 ? "is" : "are"} not sent yet. Open the list when you are online.`
          : null,
  };
}

export type GroupAccess = ReturnType<typeof useGroupAccess>;

export function GroupAccessSheet({ access }: { access: GroupAccess }) {
  if (!access.question) return null;
  return (
    <Sheet title={access.title} onClose={() => access.ask(null)}>
      <div className="space-y-4">
        <p className="break-words text-md">{access.text}</p>
        {access.error && <ErrorText>{access.error}</ErrorText>}
        <Button variant={access.danger ? "danger" : "primary"} className="w-full" disabled={access.busy} onClick={access.confirm}>
          {access.label}
        </Button>
        <Button className="w-full" onClick={() => access.ask(null)}>
          Cancel
        </Button>
      </div>
    </Sheet>
  );
}

export function LeaveGroup({ access, className = "" }: { access: GroupAccess; className?: string }) {
  return (
    <div className={`space-y-2 ${className}`}>
      <Button variant="danger" className="w-full" disabled={access.leaveBlocked !== null} onClick={() => access.ask({ kind: "leave" })}>
        Leave group
      </Button>
      {access.leaveBlocked && <p className="break-words text-sm text-muted">{access.leaveBlocked}</p>}
    </div>
  );
}
