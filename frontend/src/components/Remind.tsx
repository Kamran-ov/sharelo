import { useMutation } from "@tanstack/react-query";
import { useState } from "react";

import { api, type GroupDetail, type Schemas, type Transfer } from "../api";
import { reminderText, said } from "../lib/pay";
import { shareText, type TextOutcome } from "../lib/share";
import { useNeedsInternet } from "./Offline";
import { Button, ErrorText, INPUT } from "./ui";
import { inDemo } from "../lib/demo";
import { NotInDemo } from "./Demo";

const SHARED: Record<TextOutcome, string | null> = {
  shared: null,
  cancelled: null,
  copied: "Copied. Paste it into a message.",
  manual: "Sharing is not allowed here. Copy the text above.",
};

/** A friendly reminder (083): a text for everybody, and a notification for people with an account. */
export default function Remind({ group, transfer }: { group: GroupDetail; transfer: Transfer }) {
  const debtor = group.members.find((m) => m.id === transfer.from_member);
  const name = debtor?.display_name ?? "?";
  const [text, setText] = useState(() => reminderText(name, transfer.amount_cents, group.currency, group.name));
  const [shared, setShared] = useState<TextOutcome | null>(null);
  const offline = useNeedsInternet();
  const push = useMutation({ mutationFn: () => api<Schemas["Reminded"]>("POST", `/groups/${group.id}/members/${transfer.from_member}/remind`) });
  if (inDemo()) return <NotInDemo what="remind" />;
  return (
    <div className="space-y-4" data-testid="remind">
      <label className="block">
        <span className="text-sm text-muted">Message</span>
        <textarea className={`${INPUT} mt-1 py-2`} rows={4} value={text} onChange={(e) => setText(e.target.value)} />
      </label>
      <Button variant="primary" className="w-full" disabled={text.trim() === ""} onClick={() => void shareText(text).then(setShared)}>
        Share message
      </Button>
      {shared !== null && SHARED[shared] !== null && (
        <p role="status" className="text-sm text-muted">
          {SHARED[shared]}
        </p>
      )}
      {debtor?.profile_id != null && (
        <div className="space-y-2 border-t border-line pt-4">
          <Button className="w-full" disabled={push.isPending || push.data?.sent === true || offline !== null} onClick={() => push.mutate()}>
            {push.isPending ? "Sending…" : "Send a notification"}
          </Button>
          <p className="break-words text-sm text-muted">{name} gets it in Sharelo, with the amount and the group. At most one in 3 days.</p>
          {push.data && (
            <p role="status" className="break-words text-sm" data-testid="remind-result">
              {push.data.sent ? `Sent to ${name}.` : `${name} did not get a notification. Share the text instead.`}
            </p>
          )}
          {(push.isError || offline) && <ErrorText>{push.isError ? said(push.error) : offline}</ErrorText>}
        </div>
      )}
    </div>
  );
}
