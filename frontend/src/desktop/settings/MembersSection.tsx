// Ticket 055 §4: members (017/018) as a table with their status, the invite action inline,
// Add person as the last row, and the share link beside it.
import { useState } from "react";

import type { GroupDetail } from "../../api";
import ConfirmFirst from "../../components/ConfirmFirst";
import { LeaveGroup, useGroupAccess } from "../../components/groupAccess";
import { Button, ErrorText } from "../../components/ui";
import { useMe } from "../../auth";
import { SOLO_ADD_NOTE } from "../../pages/Settings";
import { useAddPerson } from "../../pages/useAddPerson";
import DataTable, { type Column } from "../ui/DataTable";
import Dialog from "../ui/Dialog";
import { SectionHead } from "./RuleSections";
import { inDemo } from "../../lib/demo";
import { NotInDemo } from "../../components/Demo";

type Member = GroupDetail["members"][number];

/** The three 017 states and 067's "ended" in the words a person uses: an account, a name waiting to be claimed, or
 *  someone on a guest session (no account). */
export const MEMBER_STATUS: Record<Member["status"], string> = {
  joined: "Account",
  unclaimed: "Placeholder · not joined yet",
  guest: "Guest (no account)",
  ended: "Access ended",
};

const ACTION = "min-h-8 rounded-sm border border-line bg-card px-2 text-xs font-medium hover:bg-sunken disabled:opacity-50";

function useCopy(text: string) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setState("copied");
    } catch {
      setState("failed");
    }
  };
  return { state, copy };
}

function InviteButton({ member, url }: { member: Member; url: string }) {
  const { state, copy } = useCopy(url);
  return (
    <button type="button" className={ACTION} aria-label={`Copy invite link for ${member.display_name}`} onClick={() => void copy()}>
      {state === "failed" ? "Could not copy" : state === "copied" ? "Copied" : "Copy invite link"}
    </button>
  );
}

function AddPersonRow({ group }: { group: GroupDetail }) {
  const [name, setName] = useState("");
  const { add, error } = useAddPerson(group.id, () => setName(""));
  return (
    <form
      className="flex flex-wrap items-end gap-2 rounded-card border border-line bg-card p-3"
      aria-label="Add person"
      onSubmit={(e) => {
        e.preventDefault();
        add.mutate(name);
      }}
    >
      <label className="flex min-w-60 flex-1 flex-col gap-1 text-sm">
        <span className="text-muted">Add person</span>
        <input className="h-10 rounded-sm border border-line bg-card px-2 text-sm text-ink" value={name} onChange={(e) => setName(e.target.value)} required />
      </label>
      <Button type="submit" className="min-h-10" disabled={add.isPending}>
        Add
      </Button>
      {group.is_solo && <p className="w-full text-sm text-muted">{SOLO_ADD_NOTE}</p>}
      {error && <ErrorText className="w-full break-words">{error}</ErrorText>}
    </form>
  );
}

export function MembersSection({ group }: { group: GroupDetail }) {
  const shareUrl = `${window.location.origin}/join/${group.share_token}`;
  const share = useCopy(shareUrl);
  const access = useGroupAccess(group);
  const { data: me } = useMe();
  const columns: Column<Member>[] = [
    {
      id: "name",
      header: "Name",
      sortValue: (m) => m.display_name.toLocaleLowerCase(),
      cell: (m) => (
        <span className="break-words font-medium">
          {m.display_name}
          {m.id === group.my_member_id && <span className="font-normal text-muted"> (you)</span>}
        </span>
      ),
    },
    { id: "status", header: "Status", width: "16rem", cell: (m) => <span data-testid="member-status">{MEMBER_STATUS[m.status]}</span>, sortValue: (m) => MEMBER_STATUS[m.status] },
    {
      id: "actions",
      header: "Actions",
      width: "12rem",
      cell: (m) =>
        m.status === "unclaimed" && group.can_invite !== false ? (
          <InviteButton member={m} url={shareUrl} />
        ) : m.can_end_access ? (
          <button type="button" className={ACTION} aria-label={`End access of ${m.display_name}`} onClick={() => access.ask({ kind: "end", member: m })}>
            End access
          </button>
        ) : m.can_restore_access ? (
          <button type="button" className={ACTION} aria-label={`Give ${m.display_name} access again`} onClick={() => access.ask({ kind: "restore", member: m })}>
            Give access again
          </button>
        ) : (
          <span className="text-muted">—</span>
        ),
    },
  ];
  return (
    <div className="space-y-4">
      <SectionHead title="Members">Anyone with the share link can join, or claim a placeholder name ("Are you one of these?").</SectionHead>
      <div className="grid grid-cols-[minmax(0,1fr)_20rem] items-start gap-6">
        <div className="space-y-3">
          <DataTable label="Members" rows={group.members} rowKey={(m) => m.id} columns={columns} emptyText="No members." rowLabel={(m) => m.display_name} />
          <AddPersonRow group={group} />
        </div>
        <aside className="space-y-2 rounded-card border border-line bg-card p-4" aria-label="Share link">
          <h3 className="font-heading text-md font-semibold">Share link</h3>
          {group.can_invite === false ? (
            inDemo() ? <NotInDemo what="invite" /> : <ConfirmFirst to="invite people" />
          ) : (
            <>
              <p className="break-all rounded-md bg-sunken p-3 text-sm" data-testid="share-url">
                {shareUrl}
              </p>
              <Button className="w-full" onClick={() => void share.copy()}>
                {share.state === "failed" ? "Could not copy" : share.state === "copied" ? "Copied" : "Copy link"}
              </Button>
              {me?.profile && (
                <Button className="w-full" onClick={() => access.ask({ kind: "link" })}>
                  Replace link
                </Button>
              )}
            </>
          )}
          {!group.is_solo && <LeaveGroup access={access} className="border-t border-line pt-3" />}
        </aside>
      </div>
      {access.question && (
        <Dialog title={access.title} confirmLabel={access.label} danger={access.danger} busy={access.busy} onConfirm={access.confirm} onCancel={() => access.ask(null)}>
          {access.text}
          {access.error && <ErrorText className="mt-2">{access.error}</ErrorText>}
        </Dialog>
      )}
    </div>
  );
}
