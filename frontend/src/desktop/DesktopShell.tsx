import { useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState, type CSSProperties } from "react";
import { Outlet, useMatch, useNavigate } from "react-router-dom";

import { api, type ExpenseRow, type GroupDetail, type GroupSummary } from "../api";
import { useMe } from "../auth";
import Toast, { UNDO_MS } from "../components/Toast";
import { useAddRequest } from "../pages/AddShortcut";
import { stopUploads } from "../lib/receiptUploads";
import { keptText, useExpenseActions } from "../pages/useExpenseActions";
import { AddAgainProvider } from "./addAgain";
import AddExpensePanel from "./AddExpensePanel";
import ShortcutList from "./ShortcutList";
import { useShortcuts, type Action } from "./shortcuts";
import Sidebar, { effectiveWidth, maxWidthFor, readCollapsed, SIDEBAR_DEFAULT, readWidth, writeCollapsed, writeWidth } from "./Sidebar";
import TopBar from "./TopBar";

const GO: Partial<Record<Action, string>> = {
  "go-expenses": "expenses",
  "go-balances": "balances",
  "go-insights": "insights",
  "go-recurring": "recurring",
};

/** Where a `G` shortcut goes (052): the open group, else the main group; Balances never in a solo group. */
export function goTarget(action: Action, currentId: number | null, mainGroupId: number | null | undefined, groups: GroupSummary[]): string | null {
  const section = GO[action];
  const id = currentId ?? mainGroupId ?? null;
  if (!section || id === null) return null;
  const group = groups.find((g) => g.id === id);
  if (section === "balances" && group?.is_solo) return null;
  return `/g/${id}/${section}`;
}

interface Saved {
  row: ExpenseRow;
  group: GroupDetail;
  until: number;
}

function SavedToast({ saved: { row, group, until }, inline, onDone }: { saved: Saved; inline: boolean; onDone: () => void }) {
  const actions = useExpenseActions(group, undefined);
  const [failedAt, setFailedAt] = useState<number | null>(null);
  const [undone, setUndone] = useState(false);
  return (
    <Toast
      message={failedAt === null ? `Saved ${row.description}` : "Could not undo"}
      until={failedAt === null ? until : failedAt + UNDO_MS}
      inline={inline}
      onDone={onDone}
      onUndo={
        undone
          ? undefined
          : async () => {
              setUndone(true);
              try {
                stopUploads(row.id);
                await actions.destroy(row.id);
                await actions.refresh();
                onDone();
              } catch {
                setUndone(false);
                setFailedAt(Date.now());
              }
            }
      }
    />
  );
}

/** The window's width, followed on resize (059: the sidebar's narrow-window cap). */
function useViewportWidth(): number {
  const [w, setW] = useState(() => window.innerWidth);
  useEffect(() => {
    const on = () => setW(window.innerWidth);
    window.addEventListener("resize", on);
    return () => window.removeEventListener("resize", on);
  }, []);
  return w;
}

/**
 * The desktop frame (052, docs/design/desktop.md): sidebar, top bar, full-width main area, the
 * shell's Add expense panel and the keyboard shortcuts. No bottom nav, no 480 px column.
 */
export default function DesktopShell() {
  const navigate = useNavigate();
  const { data: me } = useMe();
  const groups = useQuery({ queryKey: ["groups"], queryFn: () => api<GroupSummary[]>("GET", "/groups/") });
  const inGroup = useMatch("/g/:id/*");
  const inSection = useMatch("/g/:id/:section/*");
  const currentId = inGroup?.params.id && /^\d+$/.test(inGroup.params.id) ? Number(inGroup.params.id) : null;
  const section = inSection?.params.section ?? null;
  const mainGroupId = me?.profile?.main_group_id ?? null;

  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [storedWidth, setStoredWidth] = useState(readWidth);
  const viewport = useViewportWidth();
  const width = effectiveWidth(storedWidth, viewport);
  const resize = useCallback((w: number | null, commit: boolean) => {
    setStoredWidth(w);
    if (commit) writeWidth(w);
  }, []);
  const [adding, setAdding] = useState<{ groupId: number | null; copyOf?: ExpenseRow; category?: number } | null>(null);
  const [help, setHelp] = useState(false);
  const [saved, setSaved] = useState<Saved | null>(null);
  const [kept, setKept] = useState<{ n: number; text: string } | null>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const opener = useRef<HTMLElement | null>(null);

  const openAdd = (groupId: number | null = currentId, copyOf?: ExpenseRow, category?: number) => {
    if (adding) return;
    opener.current = document.activeElement as HTMLElement | null;
    setAdding({ groupId, copyOf, category });
  };
  useAddRequest((category) => openAdd(currentId, undefined, category));
  const closeAdd = () => {
    setAdding(null);
    const back = opener.current;
    opener.current = null;
    if (back && document.contains(back)) setTimeout(() => back.focus(), 0);
  };

  useShortcuts((action) => {
    if (action === "add") openAdd();
    else if (action === "search") searchRef.current?.focus();
    else if (action === "help") setHelp(true);
    else {
      const to = goTarget(action, currentId, mainGroupId, groups.data ?? []);
      if (to) navigate(to);
    }
  }, !help);

  const clearSaved = useCallback(() => setSaved(null), []);
  const clearKept = useCallback(() => setKept(null), []);
  const toast = (inline: boolean) => kept ? <Toast key={kept.n} message={kept.text} inline={inline} onDone={clearKept} /> : saved && <SavedToast key={saved.row.id} saved={saved} inline={inline} onDone={clearSaved} />;

  const toggle = () => {
    setCollapsed((c) => {
      writeCollapsed(!c);
      return !c;
    });
  };

  return (
    // 059: the variable lives on the shell root so every reader inside the frame sees the same
    // width; unset (the token's 248 px) until the person resizes or the window caps it.
    <div
      className="flex min-h-dvh"
      data-testid="desktop-shell"
      style={storedWidth === null && width === SIDEBAR_DEFAULT ? undefined : ({ "--sidebar-width": `${width}px` } as CSSProperties)}
    >
      <Sidebar
        groups={groups.data}
        groupsError={groups.isError ? groups.error : undefined}
        onRetryGroups={() => void groups.refetch()}
        currentId={currentId}
        me={me}
        collapsed={collapsed}
        onToggle={toggle}
        width={width}
        maxWidth={maxWidthFor(viewport)}
        onResize={resize}
      />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar groups={groups.data ?? []} currentId={currentId} section={section} mainGroupId={mainGroupId} searchRef={searchRef} onAdd={() => openAdd()} />
        <main className="mx-auto w-full max-w-(--content-max) flex-1 px-6 pb-10 [html[data-panel-open]_&]:pr-[calc(var(--panel-width)+var(--space-6))]">
          <AddAgainProvider value={openAdd}>
            <Outlet />
          </AddAgainProvider>
        </main>
      </div>
      {adding && (
        <AddExpensePanel
          groupId={adding.groupId}
          copyOf={adding.copyOf}
          category={adding.category}
          notice={toast(true)}
          onClose={closeAdd}
          onSaved={(row, group, another) => {
            if (!another) closeAdd();
            setKept(null);
            setSaved({ row, group, until: Date.now() + UNDO_MS });
          }}
          onWaits={(description, another) => {
            if (!another) closeAdd();
            setKept({ n: Date.now(), text: keptText(description) });
          }}
        />
      )}
      {help && <ShortcutList onClose={() => setHelp(false)} />}
      {!adding && toast(false)}
    </div>
  );
}
