import { Link, Outlet, useParams } from "react-router-dom";

import { ApiError, type Me } from "../api";
import { useMe } from "../auth";
import { PausedRulesCard } from "../components/PausedRules";
import { LoadFailure } from "../components/ui";
import { WaitingBlock } from "../components/Waiting";
import { shouldPromptMain } from "../lib/mainPrompt";
import { GuestBanner, MainGroupPrompt, useGroup, useKeepGroup, useRememberGroup } from "../pages/GroupShell";

/** The group route inside the desktop shell (052): the same read, banners and outlet context as
 *  the phone GroupShell, without its header and bottom nav (the sidebar and top bar replace them). */
export default function DesktopGroupFrame() {
  const { id } = useParams();
  const group = useGroup(id);
  useRememberGroup(group.data?.id);
  useKeepGroup(group.data?.id);
  const { data: me } = useMe();
  if (group.isPending) return <p className="p-6 text-muted">Loading…</p>;
  if (group.isError) {
    const missing = group.error instanceof ApiError && group.error.status === 404;
    return (
      <main className="space-y-3 p-6">
        <h1 className="font-heading text-xl font-semibold">{missing ? "Group not found" : "Something went wrong"}</h1>
        {!missing && <LoadFailure label="this group" error={group.error} retrying={group.isFetching} onRetry={() => void group.refetch()} />}
        <WaitingBlock groupId={Number(id)} />
        <Link to="/groups" className="inline-flex min-h-11 items-center font-medium text-primary underline">
          Back to groups
        </Link>
      </main>
    );
  }
  return (
    <div className="flex flex-col pt-4" data-testid="desktop-group">
      {me && !me.authenticated && <GuestBanner googleEnabled={me.google_enabled} canRegister={me.can_register} emailEnabled={me.email_enabled} />}
      {shouldPromptMain(me, group.data) && <MainGroupPrompt group={group.data} me={me as Me} />}
      <PausedRulesCard group={group.data} className="mx-5 mb-3" />
      <Outlet context={group.data} />
    </div>
  );
}
