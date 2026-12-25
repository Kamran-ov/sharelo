// Ticket 067: who can still open a group. "Replace link" and "End access", shared by both
// settings layouts; the confirm around them is a Sheet on the phone and a Dialog on the desktop.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, type GroupDetail } from "../api";
import { groupKey } from "../pages/GroupShell";
import { errorText } from "../lib/account";
import Sheet from "./Sheet";
import { Button, ErrorText } from "./ui";

export type GroupMember = GroupDetail["members"][number];

export const REPLACE_LINK_TITLE = "Replace the share link?";
export const REPLACE_LINK_TEXT = "The old link stops working. People already in the group stay.";
export const endAccessTitle = (name: string) => `End ${name}'s access?`;
export const endAccessText = (name: string) =>
  `${name} will no longer see this group. Their name, expenses and balance stay. The share link changes too, so send the new one to anyone you still want to invite.`;

/** One pending question at a time: replace the link, or end one person's access. */
export type AccessQuestion = { kind: "link" } | { kind: "end"; member: GroupMember };

export function useGroupAccess(group: GroupDetail) {
  const qc = useQueryClient();
  const [question, setQuestion] = useState<AccessQuestion | null>(null);
  const key = groupKey(String(group.id));
  const act = useMutation({
    mutationFn: async (q: AccessQuestion): Promise<GroupDetail> => {
      if (q.kind === "end") return api<GroupDetail>("POST", `/groups/${group.id}/members/${q.member.id}/end-access`);
      const { share_token } = await api<{ share_token: string }>("POST", `/groups/${group.id}/share-link`);
      return { ...(qc.getQueryData<GroupDetail>(key) ?? group), share_token };
    },
    onSuccess: (next) => {
      qc.setQueryData(key, next);
      setQuestion(null);
    },
  });
  const ask = (q: AccessQuestion | null) => {
    act.reset();
    setQuestion(q);
  };
  return {
    question,
    ask,
    confirm: () => question && act.mutate(question),
    busy: act.isPending,
    error: act.isError ? errorText(act.error) : null,
    title: question?.kind === "end" ? endAccessTitle(question.member.display_name) : REPLACE_LINK_TITLE,
    text: question?.kind === "end" ? endAccessText(question.member.display_name) : REPLACE_LINK_TEXT,
    label: question?.kind === "end" ? "End access" : "Replace link",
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
        <Button variant="danger" className="w-full" disabled={access.busy} onClick={access.confirm}>
          {access.label}
        </Button>
        <Button className="w-full" onClick={() => access.ask(null)}>
          Cancel
        </Button>
      </div>
    </Sheet>
  );
}
