import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api, ApiError, type GroupDetail, type GroupSummary } from "../api";
import { meKey, useMe } from "../auth";
import { signOut } from "../lib/push";
import Logo from "../components/Logo";
import { Button, ErrorText, INPUT, LoadFailure, SEG_TRACK, segItem } from "../components/ui";
import GuestSignOutSheet from "./GuestSignOutSheet";

// EUR first (the default for this household), then common ECB-published currencies.
export const CURRENCIES = ["EUR", "USD", "GBP", "CHF", "SEK", "NOK", "DKK", "PLN", "CZK", "HUF", "RON", "TRY", "JPY", "CAD", "AUD"];

const badge = "rounded-pill bg-sunken px-2 py-0.5 text-xs text-muted";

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
  const create = useMutation({
    mutationFn: () =>
      api<GroupDetail>("POST", "/groups/", hasMainGroup ? { name, currency } : { name, currency, as_main: asMain }),
    onSuccess: async (group) => {
      await Promise.all([qc.invalidateQueries({ queryKey: ["groups"] }), qc.invalidateQueries({ queryKey: meKey })]);
      onClose();
      onCreated?.(group, kind);
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate();
  };
  const error = create.error instanceof ApiError ? create.error.detail || create.error.code : null;
  return { hasMainGroup, kind, setKind, name, setName, currency, setCurrency, asMain, setAsMain, create, submit, error };
}

export type NewGroupFormState = ReturnType<typeof useNewGroupForm>;

/** Every field of the form, without its frame and buttons. */
export function NewGroupFields({ form }: { form: NewGroupFormState }) {
  const { kind, setKind, name, setName, currency, setCurrency, asMain, setAsMain, hasMainGroup, error } = form;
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
        <input className={`${INPUT} mt-1.5`} value={name} onChange={(e) => setName(e.target.value)} required />
      </label>
      <label className="block">
        <span className="text-sm text-muted">Currency</span>
        <select className={`${INPUT} mt-1.5`} value={currency} onChange={(e) => setCurrency(e.target.value)}>
          {CURRENCIES.map((c) => (
            <option key={c}>{c}</option>
          ))}
        </select>
      </label>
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
  return (
    <div className="fixed inset-0 z-10 flex items-end justify-center bg-overlay/60">
      <form
        role="dialog"
        aria-label="New group"
        onSubmit={form.submit}
        className="w-full max-w-[480px] space-y-4 rounded-t-sheet bg-ground px-5 pb-7 pt-5 text-ink"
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

export default function Groups() {
  const { data: me } = useMe();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [sheet, setSheet] = useState(false);
  const [guestSignOut, setGuestSignOut] = useState(false);
  const groups = useQuery({ queryKey: ["groups"], queryFn: () => api<GroupSummary[]>("GET", "/groups/") });
  const logout = useMutation({
    // 033: forgets this device's push subscription first, so the next person here gets none of ours.
    mutationFn: signOut,
    onSuccess: () => {
      qc.clear();
      navigate("/login", { replace: true });
    },
  });
  const signedIn = me?.authenticated ?? false;
  return (
    <main className="space-y-4 px-5 pb-8 pt-5">
      <header className="flex items-center justify-between gap-2">
        <span className="flex min-w-0 items-center gap-2.5">
          <Logo size={32} />
          <h1 className="font-heading text-xl font-semibold">Groups</h1>
        </span>
        <span className="flex shrink-0 items-center">
        {me?.profile && (
          <Link to="/account" className="flex min-h-11 items-center px-2 text-sm text-muted underline" data-testid="account-link">
            Account
          </Link>
        )}
        <button
          className="min-h-11 shrink-0 px-2 text-sm text-muted underline disabled:opacity-50"
          disabled={logout.isPending}
          onClick={() => (me && !me.authenticated ? setGuestSignOut(true) : logout.mutate())}
        >
          {logout.isPending ? "Signing out…" : "Sign out"}
        </button>
        </span>
      </header>
      {logout.isError && <ErrorText className="text-right">Could not sign out: {logout.error instanceof Error ? logout.error.message : "try again"}.</ErrorText>}
      {groups.isPending && <p className="text-muted">Loading…</p>}
      {groups.isError && <LoadFailure label="your groups" error={groups.error} retrying={groups.isFetching} onRetry={() => void groups.refetch()} />}
      <ul className="overflow-hidden rounded-card border border-line bg-card empty:hidden [&>li+li]:border-t [&>li+li]:border-line-subtle">
        {groups.data?.map((g) => (
          <li key={g.id}>
            <Link to={`/g/${g.id}/expenses`} className="flex min-h-14 items-center justify-between gap-2 px-4 py-3">
              <span className="min-w-0 break-words font-semibold">{g.name}</span>
              <span className="flex shrink-0 flex-wrap items-center justify-end gap-1">
                <span className={badge}>{g.currency}</span>
                {g.is_solo && <span className={badge}>just you</span>}
                {g.is_main && <span className={badge}>main</span>}
                {g.link_active === true && <span className={badge}>linked to Home</span>}
              </span>
            </Link>
          </li>
        ))}
      </ul>
      {signedIn && (
        <Button variant="primary" className="w-full" onClick={() => setSheet(true)}>
          New group
        </Button>
      )}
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
