import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, NavLink, Outlet, useParams } from "react-router-dom";

import { api, ApiError, type GroupDetail, type Me } from "../api";
import { useMe } from "../auth";
import Icon from "../components/Icon";
import Logo from "../components/Logo";
import { Button, Card, LoadFailure } from "../components/ui";
import AccountSheet from "./AccountSheet";
import GuestSignOutSheet from "./GuestSignOutSheet";

export const groupKey = (id: string | undefined) => ["group", id] as const;

export function useGroup(id: string | undefined) {
  return useQuery({
    queryKey: groupKey(id),
    queryFn: () => api<GroupDetail>("GET", `/groups/${id}/`),
    retry: false,
  });
}

export const TABS = [
  ["expenses", "Expenses", "list"],
  ["balances", "Balances", "scale"],
  ["insights", "Insights", "chart"],
  ["recurring", "Recurring", "repeat"],
  ["settings", "Settings", "settings"],
] as const;

/** Insights are Home's: only a signed-in profile with a main group has them (else 401/404). */
export function showInsights(me: Me | undefined): boolean {
  return Boolean(me?.authenticated && me.profile?.main_group_id);
}

const GRID_COLS: Record<number, string> = { 3: "grid-cols-3", 4: "grid-cols-4", 5: "grid-cols-5" };

/** A solo group (036) is a personal tracker: nothing to settle, so no Balances tab. */
export function groupTabs(insights: boolean, solo: boolean) {
  return TABS.filter(([path]) => (insights || path !== "insights") && (!solo || path !== "balances"));
}

function BottomNav({ id, insights, solo }: { id: string | undefined; insights: boolean; solo: boolean }) {
  const tabs = groupTabs(insights, solo);
  return (
    <nav className={`sticky bottom-0 z-10 grid border-t border-line bg-card pb-[env(safe-area-inset-bottom)] ${GRID_COLS[tabs.length]}`} aria-label="Group">
      {tabs.map(([path, label, icon]) => (
        <NavLink
          key={path}
          to={`/g/${id}/${path}`}
          className={({ isActive }) => `flex min-h-16 flex-col items-center justify-center gap-1 text-xs ${isActive ? "font-semibold text-primary" : "text-muted"}`}
        >
          <Icon name={icon} size={22} />
          {label}
        </NavLink>
      ))}
    </nav>
  );
}

function GuestBanner({ googleEnabled, canRegister }: { googleEnabled: boolean; canRegister: boolean }) {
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
      {sheet === "account" && <AccountSheet googleEnabled={googleEnabled} canRegister={canRegister} onClose={() => setSheet(null)} />}
      {sheet === "signout" && <GuestSignOutSheet onClose={() => setSheet(null)} />}
    </Card>
  );
}

export default function GroupShell() {
  const { id } = useParams();
  const group = useGroup(id);
  const { data: me } = useMe();
  if (group.isPending) return <p className="p-5 text-muted">Loading…</p>;
  if (group.isError) {
    const missing = group.error instanceof ApiError && group.error.status === 404;
    return (
      <main className="space-y-3 p-5">
        <h1 className="font-heading text-xl font-semibold">{missing ? "Group not found" : "Something went wrong"}</h1>
        {!missing && <LoadFailure label="this group" error={group.error} retrying={group.isFetching} onRetry={() => void group.refetch()} />}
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
      {me && !me.authenticated && <GuestBanner googleEnabled={me.google_enabled} canRegister={me.can_register} />}
      <div className="flex-1">
        <Outlet context={group.data} />
      </div>
      <BottomNav id={id} insights={showInsights(me)} solo={group.data.is_solo} />
    </div>
  );
}
