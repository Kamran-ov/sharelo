import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useParams } from "react-router-dom";

import { api, ApiError, type GroupDetail, type Me } from "../api";
import { useMe } from "../auth";
import Icon from "../components/Icon";
import Logo from "../components/Logo";
import { PausedRulesCard } from "../components/PausedRules";
import { WaitingBlock } from "../components/Waiting";
import { Button, Card, LoadFailure } from "../components/ui";
import { categoriesKey } from "../lib/categories";
import { device } from "../lib/deviceStore";
import { rememberGroup } from "../lib/lastGroup";
import { pantryKey, readList, readPantry, shoppingKey, suggestionsKey } from "./useShopping";
import { dismissPrompt, shouldPromptMain } from "../lib/mainPrompt";
import AccountSheet from "./AccountSheet";
import GuestSignOutSheet from "./GuestSignOutSheet";

export const groupKey = (id: string | undefined) => ["group", id] as const;

/** An opened group is the one the home-screen shortcut adds to (069). */
export function useRememberGroup(id: number | undefined) {
  useEffect(() => {
    if (id !== undefined) rememberGroup(id);
  }, [id]);
}

export function useGroup(id: string | undefined) {
  return useQuery({
    queryKey: groupKey(id),
    queryFn: () => api<GroupDetail>("GET", `/groups/${id}/`),
    retry: false,
  });
}

/** 073: what the add form needs is read when a group opens, on whichever tab, so it works later without a connection. */
export function useKeepGroup(group: Pick<GroupDetail, "id" | "pantry_on"> | undefined) {
  const client = useQueryClient();
  const id = group?.id;
  const pantry = group?.pantry_on ?? false;
  useEffect(() => {
    if (id === undefined || !device()) return;
    const keep = (queryKey: readonly unknown[], path: string) => void client.prefetchQuery({ queryKey, queryFn: () => api("GET", path), staleTime: 60_000 });
    keep(categoriesKey(id), `/categories/?group=${id}`);
    keep(["defaults", id], `/groups/${id}/category-defaults/`);
    keep(["descriptions", id], `/groups/${id}/descriptions/`);
    // The home-screen shortcut and Fix ask which groups there are.
    keep(["groups"], "/groups/");
    // 093: the list has to open in a shop without a connection, also when nobody looked at it before.
    if (!pantry) return;
    void client.prefetchQuery({ queryKey: shoppingKey(id), queryFn: () => readList(client, id) });
    void client.prefetchQuery({ queryKey: pantryKey(id), queryFn: () => readPantry(client, id) });
    keep(suggestionsKey(id), `/groups/${id}/shopping/suggestions/`);
  }, [id, pantry, client]);
}

export const TABS = [
  ["expenses", "Expenses", "list"],
  ["balances", "Balances", "scale"],
  ["insights", "Insights", "chart"],
  ["recurring", "Recurring", "repeat"],
  ["settings", "Settings", "settings"],
] as const;

/** 093: only with the switch of the group. */
const SHOPPING = ["shopping", "Shopping", "cart"] as const;

const GRID_COLS: Record<number, string> = { 3: "grid-cols-3", 4: "grid-cols-4", 5: "grid-cols-5", 6: "grid-cols-6" };

/** A solo group (036) is a personal tracker: nothing to settle, so no Balances tab. */
/** Every group has its own Insights (051), guests included. */
export function groupTabs(solo: boolean, pantry = false) {
  const tabs: (typeof TABS[number] | typeof SHOPPING)[] = TABS.filter(([path]) => !solo || path !== "balances");
  if (pantry) tabs.splice(1, 0, SHOPPING);
  return tabs;
}

function BottomNav({ id, solo, pantry }: { id: string | undefined; solo: boolean; pantry: boolean }) {
  const tabs = groupTabs(solo, pantry);
  // 094: the pantry is the second half of the Shopping tab; a seventh tab would not fit.
  const at = useLocation().pathname;
  const atHome = at === `/g/${id}/pantry` || at === `/g/${id}/meals`; // 096: meals belong to the pantry
  return (
    <nav className={`sticky bottom-0 z-10 grid border-t border-line bg-card pb-[env(safe-area-inset-bottom)] ${GRID_COLS[tabs.length]}`} aria-label="Group">
      {tabs.map(([path, label, icon]) => (
        <NavLink
          key={path}
          to={`/g/${id}/${path}`}
          className={({ isActive }) => `flex min-h-16 flex-col items-center justify-center gap-1 text-xs ${isActive || (atHome && path === "shopping") ? "font-semibold text-primary" : "text-muted"}`}
        >
          <Icon name={icon} size={22} />
          {label}
        </NavLink>
      ))}
    </nav>
  );
}

export function GuestBanner({ googleEnabled, canRegister, emailEnabled }: { googleEnabled: boolean; canRegister: boolean; emailEnabled: boolean }) {
  const [sheet, setSheet] = useState<"account" | "signout" | null>(null);
  return (
    <Card variant="soft" className="mx-5 mb-3 space-y-2" role="region" aria-label="Guest">
      <p className="break-words text-sm">You're a guest. Create an account to keep access on any device.</p>
      <div className="flex flex-wrap gap-2">
        <Button variant="primary" className="min-h-11" onClick={() => setSheet("account")}>
          Create account
        </Button>
        <Button variant="ghost" className="text-sm" onClick={() => setSheet("signout")}>
          Sign out
        </Button>
      </div>
      {sheet === "account" && <AccountSheet googleEnabled={googleEnabled} canRegister={canRegister} emailEnabled={emailEnabled} onClose={() => setSheet(null)} />}
      {sheet === "signout" && <GuestSignOutSheet onClose={() => setSheet(null)} />}
    </Card>
  );
}

/** One-time "Make <group> your main group (Home)?" for a profile without one (051). */
export function MainGroupPrompt({ group, me }: { group: GroupDetail; me: Me }) {
  const client = useQueryClient();
  const [hidden, setHidden] = useState(false);
  const yes = useMutation({
    mutationFn: () => api<{ main_group_id: number }>("POST", `/groups/${group.id}/make-main`),
    onSuccess: () => {
      void client.invalidateQueries();
    },
  });
  if (hidden) return null;
  return (
    <Card variant="soft" className="mx-5 mb-3 space-y-2" role="region" aria-label="Main group">
      <p className="break-words text-sm">Make {group.name} your main group (Home)?</p>
      <div className="flex flex-wrap gap-2">
        <Button variant="primary" className="min-h-11" disabled={yes.isPending} onClick={() => yes.mutate()}>
          Yes
        </Button>
        <Button
          variant="ghost"
          className="text-sm"
          onClick={() => {
            if (me.profile) dismissPrompt(me.profile.id, group.id);
            setHidden(true);
          }}
        >
          Not now
        </Button>
      </div>
      {yes.isError && <p className="text-sm text-danger" role="alert">Could not set your main group. Try again.</p>}
    </Card>
  );
}

export default function GroupShell() {
  const { id } = useParams();
  const group = useGroup(id);
  useRememberGroup(group.data?.id);
  useKeepGroup(group.data);
  const { data: me } = useMe();
  if (group.isPending) return <p className="p-5 text-muted">Loading…</p>;
  if (group.isError) {
    const missing = group.error instanceof ApiError && group.error.status === 404;
    return (
      <main className="space-y-3 p-5">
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
    <div className="flex min-h-dvh flex-col">
      <header className="flex items-center justify-between gap-3 px-5 pb-3 pt-5">
        <div className="flex min-w-0 items-center gap-2.5">
          <Logo size={32} />
          <h1 className="min-w-0 break-words font-heading text-xl font-semibold leading-tight">{group.data.name}</h1>
        </div>
        <Link to="/groups" className="flex min-h-11 shrink-0 items-center gap-1 rounded-md border border-line bg-card px-3 text-sm font-medium text-ink">
          Groups
          <Icon name="chevronDown" size={18} />
        </Link>
      </header>
      {me && !me.authenticated && <GuestBanner googleEnabled={me.google_enabled} canRegister={me.can_register} emailEnabled={me.email_enabled} />}
      {shouldPromptMain(me, group.data) && <MainGroupPrompt group={group.data} me={me as Me} />}
      <PausedRulesCard group={group.data} className="mx-5 mb-3" />
      <div className="flex-1">
        <Outlet context={group.data} />
      </div>
      <BottomNav id={id} solo={group.data.is_solo} pantry={group.data.pantry_on} />
    </div>
  );
}
