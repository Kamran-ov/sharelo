// Ticket 056: the pieces every groups list shares (phone page, desktop overview, sidebar) and the
// group settings card (type + hide) shown on the phone Settings page and the desktop Group section.

import type { ReactNode } from "react";

import { ApiError, type GroupDetail, type GroupKind } from "../api";
import { useMe } from "../auth";
import { KIND_LABEL, kindTag, type ListRow } from "../lib/groupList";
import { useGroupKind, useGroupRows, useHideGroup } from "../pages/useGroupList";
import Icon from "./Icon";
import { ErrorText, INPUT } from "./ui";

export const TAG = "rounded-pill bg-sunken px-2 py-0.5 text-xs text-muted";

/** The main group's own coloured tag (token `--tag-main`), unlike every grey tag. */
export function MainTag({ className = "" }: { className?: string }) {
  return (
    <span data-testid="main-tag" className={`shrink-0 rounded-pill bg-tag-main px-2 py-0.5 text-xs font-semibold text-tag-main-text ${className}`}>
      Main · Home
    </span>
  );
}

/** A row's tags: main or type, "just you", "linked to Home"; the currency only where asked. */
export function GroupTags({ g, currency = false, type: showType = true }: { g: ListRow; currency?: boolean; type?: boolean }) {
  const type = showType ? kindTag(g) : null;
  return (
    <>
      {currency && <span className={TAG}>{g.currency}</span>}
      {g.is_main ? <MainTag /> : type && <span className={TAG} data-testid="kind-tag">{type}</span>}
      {g.is_solo && <span className={TAG}>just you</span>}
      {g.link_active === true && <span className={TAG}>linked to Home</span>}
    </>
  );
}

/** A collapsible section header: "Settled · 24". */
export function SectionToggle({ id, label, count, open, onToggle, className = "" }: { id: string; label: string; count: number; open: boolean; onToggle: () => void; className?: string }) {
  return (
    <button
      type="button"
      aria-expanded={open}
      aria-controls={id}
      data-testid={`section-${label.toLowerCase()}`}
      onClick={onToggle}
      className={`flex min-h-11 w-full items-center gap-2 rounded-md px-1 text-left text-sm font-semibold text-muted hover:text-ink ${className}`}
    >
      <span className={`flex shrink-0 transition-transform ${open ? "rotate-90" : ""}`}>
        <Icon name="chevronRight" size={16} />
      </span>
      <span>
        {label} · {count}
      </span>
    </button>
  );
}

export function SectionHeading({ children }: { children: ReactNode }) {
  return <h2 className="px-1 pt-2 text-sm font-semibold text-muted">{children}</h2>;
}

const KINDS = Object.keys(KIND_LABEL) as GroupKind[];

/** Group type (shared by everyone in the group) and Hide (my view only), in group settings. */
export function GroupTypeCard({ group }: { group: GroupDetail }) {
  const { data: me } = useMe();
  const rows = useGroupRows();
  const kind = useGroupKind(group.id);
  const hide = useHideGroup();
  const row = rows.data?.find((g) => g.id === group.id);
  const profile = me?.profile ?? null;
  const kindError = kind.error instanceof ApiError ? kind.error.detail || kind.error.code : kind.error ? "Could not save the type" : null;
  const hideError = hide.error instanceof ApiError ? hide.error.detail || hide.error.code : hide.error ? "Could not save" : null;
  const hidden = row?.hidden_for_me ?? false;
  const canHide = hidden || (row?.settled ?? false);
  return (
    <div className="space-y-3 rounded-card border border-line bg-card p-4" data-testid="group-type-card">
      <label className="block">
        <span className="text-sm text-muted">Group type</span>
        <select
          className={`${INPUT} mt-1.5`}
          aria-label="Group type"
          value={group.kind}
          disabled={!profile || kind.isPending}
          onChange={(e) => kind.mutate(e.target.value as GroupKind)}
        >
          {KINDS.map((k) => (
            <option key={k} value={k}>
              {KIND_LABEL[k]}
            </option>
          ))}
        </select>
      </label>
      {!profile && <p className="text-sm text-muted">Sign in with an account to change the type.</p>}
      {kindError && <ErrorText>{kindError}</ErrorText>}
      {profile && !group.is_main && row && (
        <div className="space-y-1">
          <label className="flex min-h-11 items-center gap-3">
            <input
              type="checkbox"
              className="size-5"
              checked={hidden}
              disabled={!canHide || hide.isPending}
              onChange={(e) => hide.mutate({ id: group.id, hidden: e.target.checked })}
            />
            <span>Hide this group from my list</span>
          </label>
          <p className="text-sm text-muted">
            {canHide ? "Only for you. It comes back by itself when something new happens in it." : "Only settled groups can be hidden."}
          </p>
          {hideError && <ErrorText>{hideError}</ErrorText>}
        </div>
      )}
    </div>
  );
}
