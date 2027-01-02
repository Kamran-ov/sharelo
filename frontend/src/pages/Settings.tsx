import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useOutletContext } from "react-router-dom";

import ConfirmFirst, { useSendVerification } from "../components/ConfirmFirst";
import { api, ApiError, type GroupDetail, type Me, type RecurringStatus } from "../api";
import { useMe, useServerZone } from "../auth";
import { GroupAccessSheet, LeaveGroup, useGroupAccess } from "../components/groupAccess";
import { GroupTypeCard } from "../components/groupList";
import { TripSettingsCard } from "../components/TripCard";
import Icon from "../components/Icon";
import { PantryCard } from "../components/PantrySwitch";
import { ReceiptStorage } from "../components/Receipts";
import { Button, Card, ErrorText, INPUT, LoadFailure } from "../components/ui";
import { dateInZone } from "../lib/dates";
import { versionText } from "../lib/version";
import BudgetSettings from "./BudgetSettings";
import { useHomeId } from "./budgetQueries";
import DefaultSplits from "./DefaultSplits";
import ShopRules from "./ShopRules";
import { groupKey } from "./GroupShell";
import { useAddPerson } from "./useAddPerson";
import { inDemo } from "../lib/demo";
import { NotInDemo } from "../components/Demo";

const STATUS_LABEL: Record<GroupDetail["members"][number]["status"], string> = {
  joined: "joined",
  guest: "guest",
  unclaimed: "not joined yet",
  ended: "access ended",
};

export const SOLO_ADD_NOTE = "The group becomes shared. Past expenses stay yours.";

function AddPerson({ groupId, solo }: { groupId: number; solo: boolean }) {
  const [name, setName] = useState("");
  const { add, error } = useAddPerson(groupId, () => setName(""));
  return (
    <form
      className="space-y-2"
      onSubmit={(e) => {
        e.preventDefault();
        add.mutate(name);
      }}
    >
      <label className="block">
        <span className="text-sm text-muted">Add person</span>
        <input className={INPUT} value={name} onChange={(e) => setName(e.target.value)} required />
      </label>
      {solo && <p className="text-sm text-muted">{SOLO_ADD_NOTE}</p>}
      {error && (
        <p role="alert" className="break-words text-sm text-danger">
          {error}
        </p>
      )}
      <button type="submit" className="min-h-11 w-full rounded-md border border-line bg-card font-medium" disabled={add.isPending}>
        Add
      </button>
    </form>
  );
}

export const VERIFY_BANNER_TEXT = "Verify your email address.";

/** Shown only to a profile whose email is not verified yet (ticket 028). */
export function VerifyEmailBanner() {
  const { send, error } = useSendVerification();
  return (
    <Card variant="soft" className="space-y-2 p-4">
      <p className="text-md">{VERIFY_BANNER_TEXT}</p>
      {send.isSuccess ? (
        <p className="text-sm font-medium">Sent. Check your inbox.</p>
      ) : (
        <Button onClick={() => send.mutate()} disabled={send.isPending}>
          Send link
        </Button>
      )}
      {error && <ErrorText>{error}</ErrorText>}
    </Card>
  );
}

/** The one rule for the banner: a profile whose email is not verified; never a guest or a
 * verified profile. */
export function VerifyEmailGate({ me }: { me: Me | undefined }) {
  return me?.profile && !me.profile.email_verified ? <VerifyEmailBanner /> : null;
}

export const EMAIL_OFF_TEXT = "Email is off on this server: password reset and email verification links are not sent.";

/** 044 class 11: a server without an email key sends no mail at all (067).
 * Shown over https only, so a laptop or dev run (http) stays quiet. */
export function EmailOffBanner({ me, protocol = window.location.protocol }: { me: Me | undefined; protocol?: string }) {
  if (!me || me.demo || me.email_enabled || protocol !== "https:") return null;
  return (
    <div role="alert" className="rounded-card border border-danger bg-card p-4">
      <p className="break-words text-md text-danger">
        <Icon name="warning" /> {EMAIL_OFF_TEXT}
      </p>
    </div>
  );
}

export default function Settings() {
  const group = useOutletContext<GroupDetail>();
  const { data: me } = useMe();
  const qc = useQueryClient();
  const homeId = useHomeId();
  const zone = useServerZone();
  const [copied, setCopied] = useState(false);
  const [copyFailed, setCopyFailed] = useState(false);
  const access = useGroupAccess(group);
  const shareUrl = `${window.location.origin}/join/${group.share_token}`;
  const toggle = useMutation({
    mutationFn: (active: boolean) => api("POST", `/groups/${group.id}/link`, { active }),
    onSuccess: () => qc.invalidateQueries({ queryKey: groupKey(String(group.id)) }),
  });
  const status = useQuery({
    queryKey: ["recurring-status", group.id],
    queryFn: () => api<RecurringStatus>("GET", `/groups/${group.id}/recurring/status/`),
  });
  const lastRun = status.data ? (status.data.last_run_at ? dateInZone(status.data.last_run_at, zone) : "never") : "…";
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(shareUrl);
      setCopied(true);
      setCopyFailed(false);
    } catch {
      setCopyFailed(true);
    }
  };
  const toggleError = toggle.error instanceof ApiError ? toggle.error.detail || toggle.error.code : null;
  return (
    <section className="space-y-4 px-5 pb-6">
      <EmailOffBanner me={me} />
      <VerifyEmailGate me={me} />
      <div className="space-y-2 rounded-card border border-line bg-card p-4">
        <h2 className="font-heading text-lg font-semibold">Share link</h2>
        {group.can_invite === false ? (
          inDemo() ? <NotInDemo what="invite" /> : <ConfirmFirst to="invite people" />
        ) : (
          <>
            <p className="break-all rounded-md bg-sunken p-3 text-sm" data-testid="share-url">
              {shareUrl}
            </p>
            <button className="min-h-11 w-full rounded-md border border-line bg-card font-medium" onClick={copy}>
              {copyFailed ? "Could not copy" : copied ? "Copied" : "Copy link"}
            </button>
            {me?.profile && (
              <button className="min-h-11 w-full rounded-md border border-line bg-card font-medium" onClick={() => access.ask({ kind: "link" })}>
                Replace link
              </button>
            )}
          </>
        )}
      </div>
      <div className="space-y-2 rounded-card border border-line bg-card p-4">
        <h2 className="font-heading text-lg font-semibold">Members</h2>
        <ul className="space-y-1">
          {group.members.map((m) => (
            <li key={m.id} className="flex items-center justify-between gap-2" data-testid={`member-${m.id}`}>
              <span className="min-w-0 break-words">
                {m.display_name}
                {m.id === group.my_member_id && <span className="text-muted"> (you)</span>}
                <span className="text-muted"> · {STATUS_LABEL[m.status]}</span>
              </span>
              {m.can_end_access && (
                <button
                  className="min-h-11 shrink-0 px-2 text-sm font-medium text-danger"
                  aria-label={`End access of ${m.display_name}`}
                  onClick={() => access.ask({ kind: "end", member: m })}
                >
                  End access
                </button>
              )}
              {m.can_restore_access && (
                <button
                  className="min-h-11 shrink-0 px-2 text-sm font-medium text-primary"
                  aria-label={`Give ${m.display_name} access again`}
                  onClick={() => access.ask({ kind: "restore", member: m })}
                >
                  Give access again
                </button>
              )}
            </li>
          ))}
        </ul>
        <AddPerson groupId={group.id} solo={group.is_solo} />
      </div>
      <GroupAccessSheet access={access} />
      {me?.profile && (
        <Link to="/settings" data-testid="app-settings-link" className="flex min-h-11 items-center justify-between gap-2 rounded-card border border-line bg-card px-4 font-medium">
          App settings: account, categories, bank formats, import, notifications
          <Icon name="chevronRight" size={18} />
        </Link>
      )}
      <DefaultSplits group={group} />
      {homeId === group.id && <BudgetSettings group={group} />}
      <ShopRules group={group} />
      <p className="px-1 text-sm text-muted" data-testid="recurring-status">
        Recurring expenses are created by the daily job; last run: {status.isError ? "unknown" : lastRun}
      </p>
      {status.isError && <LoadFailure label="the daily job status" error={status.error} retrying={status.isFetching} onRetry={() => void status.refetch()} />}
      <GroupTypeCard group={group} />
      <TripSettingsCard group={group} />
      <PantryCard group={group} />
      <div className="px-1">
        <ReceiptStorage storage={group.receipt_storage} />
      </div>
      {group.link_active !== null && (
        <div className="space-y-2 rounded-card border border-line bg-card p-4">
          <label className="flex min-h-11 items-center gap-3">
            <input
              type="checkbox"
              className="size-5"
              checked={group.link_active}
              disabled={toggle.isPending}
              onChange={(e) => toggle.mutate(e.target.checked)}
            />
            <span>Linked to Home</span>
          </label>
          {toggleError && (
            <p role="alert" className="break-words text-sm text-danger">
              {toggleError}
            </p>
          )}
        </div>
      )}
      {!group.is_solo && <LeaveGroup access={access} />}
      <p className="px-1 text-xs text-muted" data-testid="app-version">
        {versionText(me?.version)}
      </p>
    </section>
  );
}
