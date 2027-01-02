import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api, ApiError, type GroupDetail, type GroupKind, type GroupListRow } from "../api";
import { meKey, useMe } from "../auth";
import { activeFilterCount, canCompareTrips, hasFilters, KIND_LABEL, KINDS, NO_FILTERS, openKey, organise, yearOptions, type Sort } from "../lib/groupList";
import { signOut } from "../lib/push";
import { createTrip, EMPTY_DRAFT, fieldOf } from "../lib/trip";
import { useAskBeforeSignOut, WaitingSummary } from "../components/Waiting";
import { GroupTags, SectionHeading, SectionToggle } from "../components/groupList";
import Logo from "../components/Logo";
import { PantryCheckbox } from "../components/PantrySwitch";
import TripFields from "../components/TripFields";
import { Button, Card, ErrorText, INPUT, LoadFailure, SEG_TRACK, segItem } from "../components/ui";
import { useHoldLayout } from "../desktop/useIsDesktop";
import GroupFilterSheet from "./GroupFilterSheet";
import GuestSignOutSheet from "./GuestSignOutSheet";
import { errorText, useTripDraft } from "./useTrip";
import { useGroupFilters, useGroupRows, useHideGroup, useSort, useStoredOpen } from "./useGroupList";
import { inDemo } from "../lib/demo";
import { leaveDemo } from "../components/Demo";

// EUR first (the default for this household), then common ECB-published currencies.
export const CURRENCIES = ["EUR", "USD", "GBP", "CHF", "SEK", "NOK", "DKK", "PLN", "CZK", "HUF", "RON", "TRY", "JPY", "CAD", "AUD"];

export type Kind = "shared" | "solo";

/** The new-group form's state and request (036), shared by the phone sheet and the desktop
 *  overview's side panel (055) so both send the same body. */
export function useNewGroupForm({
  hasMainGroup,
  onClose,
  onCreated,
}: {
  hasMainGroup: boolean;
  onClose: () => void;
  onCreated?: (group: GroupDetail, kind: Kind) => void;
}) {
  const qc = useQueryClient();
  const [kind, setKind] = useState<Kind>("shared");
  const [name, setName] = useState("");
  const [currency, setCurrency] = useState("EUR");
  const [asMain, setAsMain] = useState(!hasMainGroup);
  // Null until chosen by hand (091): then the server decides, and an ordinary group's request is what it always was.
  const [chosen, setChosen] = useState<GroupKind | null>(null);
  const type: GroupKind = chosen ?? (asMain ? "home" : "other");
  // Kept beside the type: another type hides the trip's values, and Trip brings them back.
  const trip = useTripDraft(() => EMPTY_DRAFT, { everyone: kind === "shared", sharing: kind === "shared" });
  const [typeError, setTypeError] = useState<string | null>(null);
  const [pantry, setPantry] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const create = useMutation({
    mutationFn: (details: ReturnType<typeof createTrip>) =>
      api<GroupDetail>("POST", "/groups/", {
        name,
        currency,
        ...(hasMainGroup ? {} : { as_main: asMain }),
        ...(chosen ? { kind: chosen } : {}),
        ...(details ? { trip: details } : {}),
        // 093: not offered for a trip, so a value chosen before the type was changed is not sent.
        ...(pantry && type !== "trip" ? { pantry_on: true } : {}),
      }),
    onSuccess: async (group) => {
      await Promise.all([qc.invalidateQueries({ queryKey: ["groups"] }), qc.invalidateQueries({ queryKey: meKey })]);
      onClose();
      onCreated?.(group, kind);
    },
    onError: (e) => {
      const field = e instanceof ApiError ? fieldOf(e.code, e.data) : null;
      if (field === "kind") setTypeError(errorText(e));
      else if (field) trip.setErrors({ [field]: errorText(e) });
      else setError(errorText(e));
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setTypeError(null);
    if (type !== "trip") return create.mutate(undefined);
    const values = trip.check();
    if (values) create.mutate(createTrip(values));
  };
  const setType = (next: GroupKind) => {
    setChosen(next);
    setTypeError(null);
  };
  return { hasMainGroup, kind, setKind, name, setName, currency, setCurrency, asMain, setAsMain, type, setType, typeError, trip, create, pantry, setPantry, submit, error };
}

export type NewGroupFormState = ReturnType<typeof useNewGroupForm>;

/** Every field of the form, without its frame and buttons. */
export function NewGroupFields({ form }: { form: NewGroupFormState }) {
  const { kind, setKind, name, setName, currency, setCurrency, asMain, setAsMain, hasMainGroup, type, setType, typeError, trip, error, pantry, setPantry } = form;
  const typeErrorId = useId();
  return (
    <>
      <div className={SEG_TRACK} role="group" aria-label="Who is it for">
        {([["shared", "Shared"], ["solo", "Just me (personal tracker)"]] as [Kind, string][]).map(([value, label]) => (
          <button key={value} type="button" aria-pressed={kind === value} className={segItem(kind === value)} onClick={() => setKind(value)}>
            {label}
          </button>
        ))}
      </div>
      {kind === "solo" && <p className="text-sm text-muted">Only your own spending: no splits, no balances. Add a person later to share it.</p>}
      <label className="block">
        <span className="text-sm text-muted">Name</span>
        <input className={`${INPUT} mt-1.5`} value={name} onChange={(e) => setName(e.target.value)} maxLength={200} required />
      </label>
      <label className="block">
        <span className="text-sm text-muted">Currency</span>
        <select className={`${INPUT} mt-1.5`} value={currency} onChange={(e) => setCurrency(e.target.value)}>
          {CURRENCIES.map((c) => (
            <option key={c}>{c}</option>
          ))}
        </select>
      </label>
      <div>
        <label className="block">
          <span className="text-sm text-muted">Group type</span>
          <select
            className={`${INPUT} mt-1.5`}
            value={type}
            onChange={(e) => setType(e.target.value as GroupKind)}
            aria-invalid={typeError ? true : undefined}
            aria-describedby={typeError ? typeErrorId : undefined}
          >
            {KINDS.map((k) => (
              <option key={k} value={k}>
                {KIND_LABEL[k]}
              </option>
            ))}
          </select>
        </label>
        {typeError && (
          <ErrorText id={typeErrorId} className="mt-1">
            {typeError}
          </ErrorText>
        )}
      </div>
      {type === "trip" ? <TripFields form={trip} currency={currency} /> : <PantryCheckbox on={pantry} onChange={setPantry} />}
      <label className="flex min-h-11 items-center gap-3">
        <input type="checkbox" className="size-5" checked={asMain} disabled={hasMainGroup} onChange={(e) => setAsMain(e.target.checked)} />
        <span>Make this my main group</span>
      </label>
      {error && <ErrorText>{error}</ErrorText>}
    </>
  );
}

/** `onCreated` gets the new group and the chosen kind (036). The kind is not stored: a group is
 *  solo while it has one member, so "Just me" only decides where the app opens next. */
export function NewGroupSheet({
  hasMainGroup,
  onClose,
  onCreated,
}: {
  hasMainGroup: boolean;
  onClose: () => void;
  onCreated?: (group: GroupDetail, kind: Kind) => void;
}) {
  const form = useNewGroupForm({ hasMainGroup, onClose, onCreated });
  useHoldLayout();
  return (
    <div className="fixed inset-0 z-10 flex items-end justify-center bg-overlay/60">
      <form
        role="dialog"
        aria-label="New group"
        onSubmit={form.submit}
        className="max-h-[calc(100dvh-24px)] w-full max-w-[480px] space-y-4 overflow-y-auto rounded-t-sheet bg-ground px-5 pb-7 pt-5 text-ink"
      >
        <h2 className="font-heading text-lg font-semibold">New group</h2>
        <NewGroupFields form={form} />
        <div className="flex gap-3">
          <Button className="min-h-14 flex-1" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" className="flex-1" disabled={form.create.isPending}>
            Create group
          </Button>
        </div>
      </form>
    </div>
  );
}

function PhoneGroupRow({ g, action }: { g: GroupListRow; action?: ReactNode }) {
  return (
    <li data-testid="group-row" data-group={g.name} data-section={g.section}>
      <div className="flex min-h-14 items-center gap-2 pr-2">
        <Link to={`/g/${g.id}/expenses`} className="flex min-h-14 min-w-0 flex-1 items-center justify-between gap-2 py-3 pl-4">
          <span className="min-w-0 break-words font-semibold">{g.name}</span>
          <span className="flex shrink-0 flex-wrap items-center justify-end gap-1">
            <GroupTags g={g} currency />
          </span>
        </Link>
        {action}
      </div>
    </li>
  );
}

const LIST = "overflow-hidden rounded-card border border-line bg-card [&>li+li]:border-t [&>li+li]:border-line-subtle";

export default function Groups() {
  const { data: me } = useMe();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [sheet, setSheet] = useState(false);
  const [filterSheet, setFilterSheet] = useState(false);
  const [guestSignOut, setGuestSignOut] = useState(false);
  const groups = useGroupRows();
  const [filters, setFilters] = useGroupFilters();
  const [sort, setSort] = useSort();
  const [settledOpen, toggleSettled] = useStoredOpen(openKey("groups", "settled"));
  const [hiddenOpen, toggleHidden] = useStoredOpen(openKey("groups", "hidden"));
  const hide = useHideGroup();
  const logout = useMutation({
    // 033: forgets this device's push subscription first, so the next person here gets none of ours.
    mutationFn: signOut,
    onSuccess: () => {
      qc.clear();
      navigate("/login", { replace: true });
    },
  });
  const leaving = useAskBeforeSignOut(() => logout.mutate());
  const signedIn = me?.authenticated ?? false;
  const rows = groups.data ?? [];
  const parts = organise(rows, filters, sort);
  const shown = parts.main.length + parts.active.length + parts.settled.length + parts.hidden.length;
  const filtered = hasFilters(filters);
  const count = activeFilterCount(filters);
  return (
    <main className="space-y-4 px-5 pb-8 pt-5">
      <header className="flex items-center justify-between gap-2">
        <span className="flex min-w-0 items-center gap-2.5">
          <Logo size={32} />
          <h1 className="font-heading text-xl font-semibold">Groups</h1>
        </span>
        <span className="flex shrink-0 items-center">
        {me?.profile && <GroupsMenu />}
        <button
          className="min-h-11 shrink-0 px-2 text-sm text-muted underline disabled:opacity-50"
          disabled={logout.isPending}
          onClick={() => (inDemo() ? leaveDemo() : me && !me.authenticated ? setGuestSignOut(true) : leaving.ask())}
        >
          {inDemo() ? "Leave the demo" : logout.isPending ? "Signing out…" : "Sign out"}
        </button>
        </span>
      </header>
      {logout.isError && <ErrorText className="text-right">Could not sign out: {logout.error instanceof Error ? logout.error.message : "try again"}.</ErrorText>}
      <WaitingSummary />
      {groups.isPending && <p className="text-muted">Loading…</p>}
      {groups.isError && <LoadFailure label="your groups" error={groups.error} retrying={groups.isFetching} onRetry={() => void groups.refetch()} />}
      {rows.length > 0 && (
        <div className="space-y-2">
          <div className="flex gap-2">
            <input
              type="search"
              aria-label="Search groups"
              placeholder="Search groups"
              className={INPUT}
              value={filters.q}
              onChange={(e) => setFilters({ ...filters, q: e.target.value })}
            />
            <Button className="min-h-11 shrink-0" aria-label={count ? `Filters, ${count} on` : "Filters"} onClick={() => setFilterSheet(true)}>
              Filters{count ? ` · ${count}` : ""}
            </Button>
          </div>
          <div className="flex items-center justify-between gap-2">
            <label className="flex items-center gap-2 text-sm text-muted">
              Sort
              <select aria-label="Sort groups" className="min-h-10 rounded-md border border-line bg-card px-2 text-sm text-ink" value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
                <option value="activity">Last activity</option>
                <option value="name">Name</option>
              </select>
            </label>
            {canCompareTrips(rows) && (
              <Link to="/trips" className="flex min-h-10 items-center text-sm font-semibold text-primary">
                Compare trips
              </Link>
            )}
            {filtered && (
              <button type="button" className="min-h-10 px-1 text-sm text-muted underline" onClick={() => setFilters(NO_FILTERS)}>
                Clear all
              </button>
            )}
          </div>
        </div>
      )}
      {parts.main.length > 0 && (
        <ul className={LIST} aria-label="Main group">
          {parts.main.map((g) => (
            <PhoneGroupRow key={g.id} g={g} />
          ))}
        </ul>
      )}
      {parts.active.length > 0 && (
        <section className="space-y-2" aria-label="Active">
          <SectionHeading>Active</SectionHeading>
          <ul className={LIST}>
            {parts.active.map((g) => (
              <PhoneGroupRow key={g.id} g={g} />
            ))}
          </ul>
        </section>
      )}
      {parts.settled.length > 0 && (
        <section className="space-y-2" aria-label="Settled">
          <SectionToggle id="settled-groups" label="Settled" count={parts.settled.length} open={settledOpen} onToggle={toggleSettled} />
          {settledOpen && (
            <ul id="settled-groups" className={LIST}>
              {parts.settled.map((g) => (
                <PhoneGroupRow key={g.id} g={g} />
              ))}
            </ul>
          )}
        </section>
      )}
      {parts.hidden.length > 0 && (
        <section className="space-y-2" aria-label="Hidden">
          <SectionToggle id="hidden-groups" label="Hidden" count={parts.hidden.length} open={hiddenOpen} onToggle={toggleHidden} />
          {hiddenOpen && (
            <ul id="hidden-groups" className={LIST}>
              {parts.hidden.map((g) => (
                <PhoneGroupRow
                  key={g.id}
                  g={g}
                  action={
                    <Button className="min-h-10 shrink-0 px-3 text-sm" disabled={hide.isPending} onClick={() => hide.mutate({ id: g.id, hidden: false })}>
                      Unhide
                    </Button>
                  }
                />
              ))}
            </ul>
          )}
          {hide.isError && <ErrorText>Could not unhide: {hide.error instanceof Error ? hide.error.message : "try again"}.</ErrorText>}
        </section>
      )}
      {filtered && shown === parts.main.length && rows.length > parts.main.length && (
        <p className="text-sm text-muted" data-testid="no-match">
          No groups match.{" "}
          <button type="button" className="underline" onClick={() => setFilters(NO_FILTERS)}>
            Clear all
          </button>
        </p>
      )}
      {signedIn && groups.isSuccess && rows.length === 0 && me?.profile && (
        <Card className="space-y-2 p-4" data-testid="groups-empty">
          <p>No groups yet. Bring your history from Splitwise, or start a new group.</p>
          <Link to="/import" className="flex min-h-11 w-full items-center justify-center rounded-md bg-primary px-4 font-semibold text-on-primary" data-testid="groups-empty-import">
            Import from Splitwise
          </Link>
        </Card>
      )}
      {signedIn && (
        <Button variant={groups.isSuccess && rows.length === 0 && me?.profile ? "secondary" : "primary"} className="w-full" onClick={() => setSheet(true)}>
          New group
        </Button>
      )}
      {filterSheet && (
        <GroupFilterSheet filters={filters} years={yearOptions(rows)} shown={shown} onChange={setFilters} onClose={() => setFilterSheet(false)} />
      )}
      {leaving.question}
      {guestSignOut && <GuestSignOutSheet onClose={() => setGuestSignOut(false)} />}
      {sheet && (
        <NewGroupSheet
          hasMainGroup={me?.profile?.main_group_id != null}
          onClose={() => setSheet(false)}
          onCreated={(g, kind) => {
            if (kind === "solo") navigate(`/g/${g.id}/expenses`);
          }}
        />
      )}
    </main>
  );
}

/** The phone groups header menu (058): app Settings, Import, Account. */
function GroupsMenu() {
  const [open, setOpen] = useState(false);
  const ITEM = "flex min-h-11 items-center px-4 text-md hover:bg-sunken";
  return (
    <span className="relative">
      <button
        type="button"
        aria-label="Menu"
        aria-expanded={open}
        aria-haspopup="menu"
        className="flex min-h-11 items-center px-2 text-sm text-muted underline"
        data-testid="groups-menu"
        onClick={() => setOpen((o) => !o)}
      >
        Menu
      </button>
      {open && (
        <span role="menu" className="absolute right-0 top-full z-30 mt-1 flex w-56 flex-col overflow-hidden rounded-card border border-line bg-card py-1 shadow-segment">
          <Link role="menuitem" to="/settings" className={ITEM} data-testid="menu-settings">
            Settings
          </Link>
          <Link role="menuitem" to="/import" className={ITEM} data-testid="menu-import">
            Import
          </Link>
          <Link role="menuitem" to="/account" className={ITEM} data-testid="account-link">
            Account
          </Link>
        </span>
      )}
    </span>
  );
}
