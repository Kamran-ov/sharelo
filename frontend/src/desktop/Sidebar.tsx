import { useState } from "react";
import { Link, NavLink } from "react-router-dom";

import type { GroupSummary, Me } from "../api";
import Icon, { type IconName } from "../components/Icon";
import Logo from "../components/Logo";
import { LoadFailure } from "../components/ui";
import AccountSheet from "../pages/AccountSheet";
import { orderGroups } from "./AddExpensePanel";

export const COLLAPSED_KEY = "sharelo.sidebar.collapsed";

/** Per-device memory; storage can throw (private mode, blocked site data): then it is expanded. */
export function readCollapsed(): boolean {
  try {
    return window.localStorage.getItem(COLLAPSED_KEY) === "1";
  } catch {
    return false;
  }
}

export function writeCollapsed(on: boolean): void {
  try {
    window.localStorage.setItem(COLLAPSED_KEY, on ? "1" : "0");
  } catch {
    // Not remembered on this device; the sidebar still works.
  }
}

/** A group's sections in the sidebar (052); a solo group (036) has nothing to settle. */
export function groupSections(solo: boolean): [string, string, IconName][] {
  const all: [string, string, IconName][] = [
    ["expenses", "Expenses", "list"],
    ["balances", "Balances", "scale"],
    ["recurring", "Recurring", "repeat"],
    ["insights", "Insights", "chart"],
    ["bank-import", "Import", "upload"],
  ];
  return all.filter(([path]) => !solo || path !== "balances");
}

const item = (collapsed: boolean, active: boolean, indent = false) =>
  `flex min-h-10 items-center gap-3 rounded-md px-3 text-sm ${indent && !collapsed ? "pl-8" : ""} ${collapsed ? "justify-center" : ""} ${
    active ? "bg-highlight-soft font-semibold text-primary" : "text-ink hover:bg-sunken"
  }`;

function Label({ collapsed, children }: { collapsed: boolean; children: string }) {
  return collapsed ? <span className="sr-only">{children}</span> : <span className="min-w-0 truncate">{children}</span>;
}

export default function Sidebar({
  groups,
  groupsError,
  onRetryGroups,
  currentId,
  me,
  collapsed,
  onToggle,
}: {
  groups: GroupSummary[] | undefined;
  groupsError?: unknown;
  onRetryGroups?: () => void;
  currentId: number | null;
  me: Me | undefined;
  collapsed: boolean;
  onToggle: () => void;
}) {
  const [account, setAccount] = useState(false);
  const ordered = orderGroups(groups ?? []);
  const current = ordered.find((g) => g.id === currentId);
  return (
    <nav
      aria-label="Sidebar"
      data-collapsed={collapsed ? "true" : "false"}
      className={`sticky top-0 flex h-dvh shrink-0 flex-col border-r border-line bg-card ${collapsed ? "w-(--sidebar-width-collapsed)" : "w-(--sidebar-width)"}`}
    >
      <div className={`flex min-h-(--topbar-height) items-center gap-2 border-b border-line px-3 ${collapsed ? "justify-center" : "justify-between"}`}>
        {!collapsed && (
          <span className="flex items-center gap-2 font-heading text-lg font-semibold">
            <Logo size={28} />
            Sharelo
          </span>
        )}
        <button
          type="button"
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          aria-expanded={!collapsed}
          title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          className="flex size-9 items-center justify-center rounded-md text-muted hover:bg-sunken"
          onClick={onToggle}
        >
          <Icon name="sidebar" size={18} />
        </button>
      </div>
      <div className="min-h-0 flex-1 space-y-1 overflow-y-auto p-2">
        <NavLink to="/groups" end title="Home" className={({ isActive }) => item(collapsed, isActive)}>
          <Icon name="home" size={18} />
          <Label collapsed={collapsed}>Home</Label>
        </NavLink>
        {!collapsed && <p className="px-3 pb-1 pt-4 text-xs font-semibold uppercase tracking-wide text-muted">Groups</p>}
        {groupsError ? <LoadFailure label="your groups" error={groupsError} onRetry={onRetryGroups ?? (() => {})} /> : null}
        <ul className="space-y-1" aria-label="Groups">
          {ordered.map((g) => {
            const isCurrent = g.id === currentId;
            return (
              <li key={g.id} data-testid="sidebar-group" data-group={g.name}>
                <Link to={`/g/${g.id}/expenses`} title={g.name} aria-current={isCurrent ? "true" : undefined} className={item(collapsed, isCurrent && !collapsed)}>
                  <span className="flex size-6 shrink-0 items-center justify-center rounded-sm bg-sunken font-heading text-xs font-semibold" aria-hidden="true">
                    {g.name.slice(0, 1).toUpperCase()}
                  </span>
                  <Label collapsed={collapsed}>{g.name}</Label>
                  {!collapsed && g.is_main && <span className="ml-auto shrink-0 rounded-pill bg-sunken px-2 text-xs text-muted">Home</span>}
                  {!collapsed && g.is_solo && <span className="ml-auto shrink-0 rounded-pill bg-sunken px-2 text-xs text-muted">just you</span>}
                </Link>
                {isCurrent && current && (
                  <ul className="mt-1 space-y-1" aria-label={`${g.name} sections`}>
                    {groupSections(current.is_solo).map(([path, label, icon]) => (
                      <li key={path}>
                        <NavLink to={`/g/${g.id}/${path}`} title={label} className={({ isActive }) => item(collapsed, isActive, true)}>
                          <Icon name={icon} size={18} />
                          <Label collapsed={collapsed}>{label}</Label>
                        </NavLink>
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            );
          })}
        </ul>
      </div>
      <div className="space-y-1 border-t border-line p-2">
        {currentId !== null && (
          <NavLink to={`/g/${currentId}/settings`} title="Settings" className={({ isActive }) => item(collapsed, isActive)}>
            <Icon name="settings" size={18} />
            <Label collapsed={collapsed}>Settings</Label>
          </NavLink>
        )}
        {me?.authenticated ? (
          <NavLink to="/account" title="Account" className={({ isActive }) => item(collapsed, isActive)}>
            <Icon name="user" size={18} />
            <Label collapsed={collapsed}>Account</Label>
          </NavLink>
        ) : (
          <button type="button" title="Create account" className={`${item(collapsed, false)} w-full`} onClick={() => setAccount(true)}>
            <Icon name="user" size={18} />
            <Label collapsed={collapsed}>Create account</Label>
          </button>
        )}
      </div>
      {account && me && <AccountSheet googleEnabled={me.google_enabled} canRegister={me.can_register} onClose={() => setAccount(false)} />}
    </nav>
  );
}
