import { useId, useRef, useState, type KeyboardEvent, type RefObject } from "react";
import { useNavigate } from "react-router-dom";

import type { GroupSummary } from "../api";
import Icon from "../components/Icon";
import { orderGroups } from "./AddExpensePanel";
import { useUrlSearchText } from "./useUrlSearchText";

/** Where Enter in the top-bar search goes (052): the open group's list, else the main group's Home
 *  list (linked trips included, 032 `home=1`); null when there is neither. The URL is the only filter state. */
export function searchTarget(text: string, currentId: number | null, mainGroupId: number | null | undefined): string | null {
  const q = new URLSearchParams();
  const trimmed = text.trim();
  if (currentId !== null) {
    if (trimmed) q.set("q", trimmed);
    return `/g/${currentId}/expenses${q.toString() ? `?${q}` : ""}`;
  }
  if (mainGroupId == null) return null;
  q.set("home", "1");
  if (trimmed) q.set("q", trimmed);
  return `/g/${mainGroupId}/expenses?${q}`;
}

function GroupSwitcher({ groups, current, section }: { groups: GroupSummary[]; current: GroupSummary | undefined; section: string | null }) {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const listId = useId();
  const button = useRef<HTMLButtonElement>(null);
  const ordered = orderGroups(groups);
  const go = (g: GroupSummary) => {
    setOpen(false);
    const keep = section && !(g.is_solo && section === "balances") ? section : "expenses";
    navigate(`/g/${g.id}/${keep}`);
    button.current?.focus();
  };
  const key = (e: KeyboardEvent) => {
    if (!open) {
      if (e.key === "ArrowDown" || e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        setActive(Math.max(0, ordered.findIndex((g) => g.id === current?.id)));
        setOpen(true);
      }
      return;
    }
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const step = e.key === "ArrowDown" ? 1 : -1;
      setActive((a) => (a + step + ordered.length) % ordered.length);
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (ordered[active]) go(ordered[active]);
    } else if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      setOpen(false);
    } else if (e.key === "Tab") setOpen(false);
  };
  return (
    <div className="relative min-w-24 shrink">
      <button
        ref={button}
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        aria-label={`Group: ${current?.name ?? "none open"}. Switch group`}
        aria-activedescendant={open && ordered[active] ? `${listId}-${ordered[active].id}` : undefined}
        className="flex min-h-10 min-w-0 items-center gap-2 rounded-md px-2 hover:bg-sunken"
        onClick={() => setOpen((o) => !o)}
        onKeyDown={key}
        onBlur={() => setOpen(false)}
      >
        <h1 className="min-w-0 truncate font-heading text-lg font-semibold">{current?.name ?? "All groups"}</h1>
        <span className="shrink-0">
          <Icon name="chevronDown" size={18} />
        </span>
      </button>
      {open && (
        <ul id={listId} role="listbox" aria-label="Groups" className="absolute left-0 top-full z-40 mt-1 max-h-80 min-w-64 overflow-y-auto rounded-md border border-line bg-card py-1 text-sm">
          {ordered.map((g, i) => (
            <li
              key={g.id}
              id={`${listId}-${g.id}`}
              role="option"
              aria-selected={g.id === current?.id}
              className={`flex cursor-pointer items-center justify-between gap-3 px-3 py-2 ${i === active ? "bg-highlight-soft" : ""}`}
              onMouseDown={(e) => {
                e.preventDefault();
                go(g);
              }}
            >
              <span className="min-w-0 truncate">{g.name}</span>
              <span className="text-xs text-muted">{g.currency}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function TopBar({
  groups,
  currentId,
  section,
  mainGroupId,
  searchRef,
  onAdd,
}: {
  groups: GroupSummary[];
  currentId: number | null;
  section: string | null;
  mainGroupId: number | null | undefined;
  searchRef: RefObject<HTMLInputElement>;
  onAdd: () => void;
}) {
  const navigate = useNavigate();
  // 059: one search box. On Expenses it is the table's text filter (the URL `q`); elsewhere Enter
  // opens the expense search as before (052).
  const filtering = section === "expenses" && currentId !== null;
  const { text, setText, flush } = useUrlSearchText(filtering);
  const current = groups.find((g) => g.id === currentId);
  const target = (t: string) => searchTarget(t, currentId, mainGroupId);
  const canSearch = target("") !== null;
  return (
    <header className="sticky top-0 z-20 flex min-h-(--topbar-height) items-center gap-4 border-b border-line bg-ground px-6 [html[data-panel-open]_&]:pr-[calc(var(--panel-width)+var(--space-6))]">
      <GroupSwitcher groups={groups} current={current} section={section} />
      {current && (
        <span data-testid="group-currency" title="Group currency" className="shrink-0 rounded-pill bg-sunken px-2.5 py-0.5 text-xs font-semibold text-muted">
          {current.currency}
        </span>
      )}
      <form
        role="search"
        className="ml-auto flex min-w-0 max-w-md flex-1 items-center gap-2 rounded-md border border-line bg-card px-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (filtering) {
            flush();
            return;
          }
          const to = target(text);
          if (to) navigate(to);
        }}
      >
        <Icon name="search" size={18} />
        <input
          ref={searchRef}
          type="search"
          aria-label="Search"
          disabled={!canSearch}
          placeholder={filtering ? "Filter these expenses  ( / )" : canSearch ? "Search expenses  ( / )" : "Choose a main group to search"}
          className="h-9 min-w-0 flex-1 bg-transparent text-sm text-ink outline-none"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Escape") {
              if (filtering) flush("");
              else setText("");
              e.currentTarget.blur();
            }
          }}
        />
      </form>
      <button
        type="button"
        aria-label="Add expense"
        aria-keyshortcuts="N"
        className="inline-flex min-h-10 shrink-0 items-center gap-2 rounded-md bg-primary px-4 text-sm font-semibold text-on-primary hover:bg-primary-hover"
        onClick={onAdd}
      >
        <Icon name="plus" size={18} />
        Add expense
      </button>
    </header>
  );
}
