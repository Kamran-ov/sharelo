import { useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { Link, NavLink } from "react-router-dom";

import type { Me } from "../api";
import { MainTag } from "../components/groupList";
import Icon, { type IconName } from "../components/Icon";
import Logo from "../components/Logo";
import { ErrorText, LoadFailure } from "../components/ui";
import { NO_FILTERS, openKey, organise, readStored, settledByYear, writeStored, type ListRow } from "../lib/groupList";
import AccountSheet from "../pages/AccountSheet";
import { GuestSignOutBody } from "../pages/GuestSignOutSheet";
import SidePanel from "./ui/SidePanel";
import { useAskBeforeSignOut } from "../components/Waiting";
import { useSignOut } from "./useSignOut";
import { inDemo, kept } from "../lib/demo";
import { leaveDemo } from "../components/Demo";

export const COLLAPSED_KEY = "sharelo.sidebar.collapsed";

/** Per-device memory; storage can throw (private mode, blocked site data): then it is expanded. */
export function readCollapsed(): boolean {
  try {
    return kept.getItem(COLLAPSED_KEY) === "1";
  } catch {
    return false;
  }
}

export function writeCollapsed(on: boolean): void {
  try {
    kept.setItem(COLLAPSED_KEY, on ? "1" : "0");
  } catch {
    // Not remembered on this device; the sidebar still works.
  }
}

export const WIDTH_KEY = "sharelo.sidebar.width";
/** 059: the drag range; the default is the `--sidebar-width` token (248 px), kept here only to
 *  compute the narrow-window cap and the handle's `aria-valuenow`. */
export const SIDEBAR_MIN = 200;
export const SIDEBAR_MAX = 480;
export const SIDEBAR_DEFAULT = 248;
/** Pixels always left for the top bar and main: at the 1024 px desktop minimum the sidebar is at
 *  most 264 px, so main keeps 280 px with a 480 px SidePanel open (296 px with today's 248). */
export const MAIN_MIN_WIDTH = 760;
export const RESIZE_STEP = 16;

/** Rounded and clamped to 200–480; anything that is not a finite number is null (= default). */
export function clampWidth(n: number): number | null {
  if (!Number.isFinite(n)) return null;
  return Math.min(SIDEBAR_MAX, Math.max(SIDEBAR_MIN, Math.round(n)));
}

/** The widest the sidebar may be in this window (never below the minimum). */
export function maxWidthFor(viewport: number): number {
  return Math.min(SIDEBAR_MAX, Math.max(SIDEBAR_MIN, viewport - MAIN_MIN_WIDTH));
}

/** The width shown: the remembered one (or the default), capped for a narrow window. The
 *  remembered value itself is never changed by the cap. */
export function effectiveWidth(stored: number | null, viewport: number): number {
  return Math.min(stored ?? SIDEBAR_DEFAULT, maxWidthFor(viewport));
}

export function readWidth(): number | null {
  try {
    const raw = kept.getItem(WIDTH_KEY);
    return raw === null || raw.trim() === "" ? null : clampWidth(Number(raw));
  } catch {
    return null;
  }
}

/** null forgets the width (double-click reset). */
export function writeWidth(n: number | null): void {
  try {
    if (n === null) kept.removeItem(WIDTH_KEY);
    else kept.setItem(WIDTH_KEY, String(n));
  } catch {
    // Not remembered on this device; the sidebar still resizes.
  }
}

/**
 * The drag handle on the sidebar's right edge (059): a WAI-ARIA window splitter. A drag writes
 * the width once when it ends — on release, cancel or lost capture alike, so a cancelled drag
 * never leaves the page unselectable or the shown width unremembered.
 */
function ResizeHandle({ width, max, onResize }: { width: number; max: number; onResize: (w: number | null, commit: boolean) => void }) {
  const drag = useRef<{ x: number; start: number; last: number } | null>(null);
  const clampTo = (n: number) => Math.min(max, Math.max(SIDEBAR_MIN, Math.round(n)));
  const end = () => {
    const d = drag.current;
    if (!d) return;
    drag.current = null;
    document.body.classList.remove("select-none");
    onResize(d.last, true);
  };
  const key = (e: KeyboardEvent) => {
    const next =
      e.key === "ArrowLeft" ? width - RESIZE_STEP : e.key === "ArrowRight" ? width + RESIZE_STEP : e.key === "Home" ? SIDEBAR_MIN : e.key === "End" ? max : null;
    if (e.key === "Enter") {
      e.preventDefault();
      onResize(null, true);
    } else if (next !== null) {
      e.preventDefault();
      onResize(clampTo(next), true);
    }
  };
  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label="Resize sidebar"
      aria-valuemin={SIDEBAR_MIN}
      aria-valuemax={max}
      aria-valuenow={width}
      tabIndex={0}
      title="Drag to resize · double-click to reset"
      data-testid="sidebar-resize"
      className="absolute -right-1 top-0 z-10 h-full w-1.5 cursor-col-resize outline-none hover:bg-highlight focus-visible:bg-highlight"
      onPointerDown={(e: PointerEvent<HTMLDivElement>) => {
        if (e.button !== 0) return;
        e.preventDefault();
        e.currentTarget.setPointerCapture?.(e.pointerId);
        drag.current = { x: e.clientX, start: width, last: width };
        document.body.classList.add("select-none");
      }}
      onPointerMove={(e) => {
        const d = drag.current;
        if (!d) return;
        d.last = clampTo(d.start + e.clientX - d.x);
        onResize(d.last, false);
      }}
      onPointerUp={end}
      onPointerCancel={end}
      onLostPointerCapture={end}
      onDoubleClick={() => onResize(null, true)}
      onKeyDown={key}
    />
  );
}

/** A group's sections in the sidebar (052); a solo group (036) has nothing to settle. */
export function groupSections(solo: boolean, pantry = false): [string, string, IconName][] {
  const all: [string, string, IconName][] = [
    ["expenses", "Expenses", "list"],
    ["balances", "Balances", "scale"],
    ["recurring", "Recurring", "repeat"],
    ["insights", "Insights", "chart"],
    ["bank-import", "Import", "upload"],
  ];
  if (pantry) all.splice(1, 0, ["shopping", "Shopping", "cart"], ["pantry", "Pantry", "jar"]);
  return all.filter(([path]) => !solo || path !== "balances");
}

const item = (collapsed: boolean, active: boolean, indent = false) =>
  `flex min-h-10 items-center gap-3 rounded-md px-3 text-sm ${indent && !collapsed ? "pl-8" : ""} ${collapsed ? "justify-center" : ""} ${
    active ? "bg-highlight-soft font-semibold text-primary" : "text-ink hover:bg-sunken"
  }`;

function Label({ collapsed, children }: { collapsed: boolean; children: string }) {
  return collapsed ? <span className="sr-only">{children}</span> : <span className="min-w-0 truncate">{children}</span>;
}

function SidebarToggle({ label, count, open, onToggle, collapsed, indent = false }: { label: string; count: number; open: boolean; onToggle: () => void; collapsed: boolean; indent?: boolean }) {
  if (collapsed) return null;
  return (
    <button
      type="button"
      aria-expanded={open}
      data-testid={`sidebar-section-${label.toLowerCase().replace(/\s+/g, "-")}`}
      onClick={onToggle}
      className={`flex min-h-9 w-full items-center gap-1.5 rounded-md px-3 text-left text-xs font-semibold uppercase tracking-wide text-muted hover:bg-sunken ${indent ? "pl-6" : ""}`}
    >
      <span className={`flex shrink-0 transition-transform ${open ? "rotate-90" : ""}`}>
        <Icon name="chevronRight" size={14} />
      </span>
      {label} · {count}
    </button>
  );
}

/** Expanded state per device for one sidebar section; forced open while it holds the current
 *  group or a search is typed, without overwriting what the person chose. */
function useOpen(key: string, forced: boolean): [boolean, () => void] {
  const [open, setOpen] = useState(() => readStored(key) === "1");
  return [
    open || forced,
    () => {
      const next = !(open || forced);
      setOpen(next);
      writeStored(key, next ? "1" : "0");
    },
  ];
}

function YearBucket({ year, rows, render, currentId, searching, collapsed }: { year: string; rows: ListRow[]; render: (g: ListRow) => ReactNode; currentId: number | null; searching: boolean; collapsed: boolean }) {
  const [open, toggle] = useOpen(openKey("sidebar", `settled.${year}`), searching || rows.some((g) => g.id === currentId));
  return (
    <li>
      <SidebarToggle label={year} count={rows.length} open={open} onToggle={toggle} collapsed={collapsed} indent />
      {open && <ul className="space-y-1">{rows.map(render)}</ul>}
    </li>
  );
}

export default function Sidebar({
  groups,
  groupsError,
  onRetryGroups,
  currentId,
  me,
  collapsed,
  onToggle,
  width = SIDEBAR_DEFAULT,
  maxWidth = SIDEBAR_MAX,
  onResize,
}: {
  groups: ListRow[] | undefined;
  groupsError?: unknown;
  onRetryGroups?: () => void;
  currentId: number | null;
  me: Me | undefined;
  collapsed: boolean;
  onToggle: () => void;
  /** 059: the shown width (the shell sets `--sidebar-width` to it) and its cap in this window. */
  width?: number;
  maxWidth?: number;
  onResize?: (width: number | null, commit: boolean) => void;
}) {
  const [account, setAccount] = useState(false);
  const [guestSignOut, setGuestSignOut] = useState(false);
  const logout = useSignOut();
  const leaving = useAskBeforeSignOut(() => logout.mutate());
  const name = me?.profile?.display_name ?? (me && !me.authenticated && (me.guest_memberships?.length ?? 0) > 0 ? "Guest" : null);
  const [q, setQ] = useState("");
  const searching = !collapsed && q.trim() !== "";
  const parts = organise(groups ?? [], { ...NO_FILTERS, q: collapsed ? "" : q }, "activity");
  const current = (groups ?? []).find((g) => g.id === currentId);
  const holds = (list: ListRow[]) => list.some((g) => g.id === currentId);
  const [settledOpen, toggleSettled] = useOpen(openKey("sidebar", "settled"), searching || holds(parts.settled));
  const [hiddenOpen, toggleHidden] = useOpen(openKey("sidebar", "hidden"), searching || holds(parts.hidden));
  const renderGroup = (g: ListRow) => {
    const isCurrent = g.id === currentId;
    return (
      <li key={g.id} data-testid="sidebar-group" data-group={g.name}>
        <Link to={`/g/${g.id}/expenses`} title={g.name} aria-current={isCurrent ? "true" : undefined} className={item(collapsed, isCurrent && !collapsed)}>
          <span className="flex size-6 shrink-0 items-center justify-center rounded-sm bg-sunken font-heading text-xs font-semibold" aria-hidden="true">
            {g.name.slice(0, 1).toUpperCase()}
          </span>
          <Label collapsed={collapsed}>{g.name}</Label>
          {!collapsed && g.is_main && <MainTag className="ml-auto" />}
          {!collapsed && !g.is_main && g.is_solo && <span className="ml-auto shrink-0 rounded-pill bg-sunken px-2 text-xs text-muted">just you</span>}
        </Link>
        {isCurrent && current && (
          <ul className="mt-1 space-y-1" aria-label={`${g.name} sections`}>
            {groupSections(current.is_solo, current.pantry_on).map(([path, label, icon]) => (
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
  };
  const buckets = settledByYear(parts.settled);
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
        {me?.authenticated && (
          <NavLink to="/import" title="Import" className={({ isActive }) => item(collapsed, isActive)} data-testid="sidebar-import">
            <Icon name="upload" size={18} />
            <Label collapsed={collapsed}>Import</Label>
          </NavLink>
        )}
        {!collapsed && <p className="px-3 pb-1 pt-4 text-xs font-semibold uppercase tracking-wide text-muted">Groups</p>}
        {!collapsed && (groups?.length ?? 0) > 0 && (
          <div className="px-1 pb-1">
            <input
              type="search"
              aria-label="Search groups in the sidebar"
              placeholder="Search groups"
              className="h-8 w-full min-w-0 rounded-sm border border-line bg-card px-2 text-sm text-ink"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
          </div>
        )}
        {groupsError ? <LoadFailure label="your groups" error={groupsError} onRetry={onRetryGroups ?? (() => {})} /> : null}
        <ul className="space-y-1" aria-label="Groups">
          {parts.main.map(renderGroup)}
          {parts.active.map(renderGroup)}
        </ul>
        {parts.settled.length > 0 && (
          <div>
            <SidebarToggle label="Settled" count={parts.settled.length} open={settledOpen} onToggle={toggleSettled} collapsed={collapsed} />
            {settledOpen && (
              <ul className="space-y-1" aria-label="Settled groups">
                {buckets[0].year === null
                  ? buckets[0].rows.map(renderGroup)
                  : buckets.map((b) => <YearBucket key={b.year} year={b.year as string} rows={b.rows} render={renderGroup} currentId={currentId} searching={searching} collapsed={collapsed} />)}
              </ul>
            )}
          </div>
        )}
        {parts.hidden.length > 0 && (
          <div>
            <SidebarToggle label="Hidden" count={parts.hidden.length} open={hiddenOpen} onToggle={toggleHidden} collapsed={collapsed} />
            {hiddenOpen && (
              <ul className="space-y-1" aria-label="Hidden groups">
                {parts.hidden.map(renderGroup)}
              </ul>
            )}
          </div>
        )}
        {searching && parts.active.length + parts.settled.length + parts.hidden.length === 0 && <p className="px-3 text-sm text-muted">No groups match.</p>}
      </div>
      <div className="space-y-1 border-t border-line p-2" data-testid="sidebar-account">
        {name !== null && (
          <p title={name} className={`flex min-h-10 items-center gap-3 px-3 text-sm font-semibold ${collapsed ? "justify-center" : ""}`} data-testid="sidebar-name">
            <span className="flex size-6 shrink-0 items-center justify-center rounded-pill bg-sunken font-heading text-xs" aria-hidden="true">
              {name.slice(0, 1).toUpperCase()}
            </span>
            <Label collapsed={collapsed}>{name}</Label>
          </p>
        )}
        {currentId !== null && (
          <NavLink to={`/g/${currentId}/settings`} title="Group settings" className={({ isActive }) => item(collapsed, isActive)}>
            <Icon name="settings" size={18} />
            <Label collapsed={collapsed}>Group settings</Label>
          </NavLink>
        )}
        {me?.authenticated ? (
          <NavLink to="/settings" title="Settings" className={({ isActive }) => item(collapsed, isActive)}>
            <Icon name="user" size={18} />
            <Label collapsed={collapsed}>Settings</Label>
          </NavLink>
        ) : (
          <button type="button" title="Create account" className={`${item(collapsed, false)} w-full`} onClick={() => setAccount(true)}>
            <Icon name="user" size={18} />
            <Label collapsed={collapsed}>Create account</Label>
          </button>
        )}
        {name !== null && (
          <button
            type="button"
            title={inDemo() ? "Leave the demo" : "Sign out"}
            data-testid="sidebar-sign-out"
            disabled={logout.isPending}
            className={`${item(collapsed, false)} w-full`}
            onClick={() => (inDemo() ? leaveDemo() : me && !me.authenticated ? setGuestSignOut(true) : leaving.ask())}
          >
            <Icon name="logout" size={18} />
            <Label collapsed={collapsed}>{inDemo() ? "Leave the demo" : logout.isPending ? "Signing out…" : "Sign out"}</Label>
          </button>
        )}
        {logout.isError && (
          <ErrorText className="px-3 text-sm">Could not sign out: {logout.error instanceof Error ? logout.error.message : "try again"}.</ErrorText>
        )}
      </div>
      {!collapsed && onResize && <ResizeHandle width={width} max={maxWidth} onResize={onResize} />}
      {leaving.question}
      {guestSignOut && (
        <SidePanel title="Sign out" onClose={() => setGuestSignOut(false)}>
          <GuestSignOutBody onClose={() => setGuestSignOut(false)} />
        </SidePanel>
      )}
      {account && me && <AccountSheet googleEnabled={me.google_enabled} canRegister={me.can_register} emailEnabled={me.email_enabled} onClose={() => setAccount(false)} />}
    </nav>
  );
}
