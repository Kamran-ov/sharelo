import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";

import { api, type GroupSummary, type Me } from "../api";
import { meKey, useMe } from "../auth";
import ConfirmFirst, { useMustConfirm } from "../components/ConfirmFirst";
import GoogleButton from "../components/GoogleButton";
import { LegalLinks } from "../components/LegalLinks";
import Dialog from "../desktop/ui/Dialog";
import Icon from "../components/Icon";
import OwnNames from "../components/OwnNames";
import PaymentDetails from "../components/PaymentDetails";
import { AiConsent } from "../components/ReadReceipt";
import Sheet from "../components/Sheet";
import { Button, Card, ErrorText, Field, LoadingBlock, QueryState } from "../components/ui";
import { mainGroupSentence } from "../lib/mainPrompt";
import { confirmWordTyped, deleteSummary, errorText, passwordMismatch, setLoginNotice, type DeletePreview } from "../lib/account";
import { currentSubscription, keepThisDevice, forgetThisPerson } from "../lib/push";
import { apiUrl, inDemo } from "../lib/demo";
import { NotInDemo } from "../components/Demo";

type Profile = NonNullable<Me["profile"]>;

export default function Account() {
  const meQuery = useMe();
  const me = meQuery.data;
  const [sheet, setSheet] = useState<"email" | "password" | "delete" | null>(null);
  // load-state: the shell's me query; RequireAccess already shows its failure.
  if (!me) return <LoadingBlock label="your account" className="m-5" />;
  // To /login, not /groups: right after a delete this page re-renders signed out while its own
  // navigate("/login") is pending, and two redirects to different places race (seen in CI).
  // A guest session is sent on to /groups by the sign-in page itself.
  if (!me.profile) return <Navigate to="/login" replace />;
  const profile = me.profile;
  const close = () => setSheet(null);
  return (
    <main className="space-y-4 px-5 pb-8 pt-5">
      <header className="flex items-center gap-2">
        <Link to="/groups" aria-label="Back to groups" className="flex size-11 items-center justify-center rounded-md text-muted">
          <Icon name="chevronLeft" />
        </Link>
        <h1 className="font-heading text-xl font-semibold">Account</h1>
      </header>
      <MainGroupCard profile={profile} />
      <Card className="space-y-2 p-4">
        <h2 className="font-heading text-lg font-semibold">Email</h2>
        <p className="break-all text-md" data-testid="account-email">
          {profile.email}
        </p>
        {inDemo() ? (
          <NotInDemo what="account" />
        ) : profile.has_password ? (
          <Button onClick={() => setSheet("email")} data-testid="change-email">
            Change email
          </Button>
        ) : (
          <p className="text-sm text-muted">Your account signs in with Google, so its email follows your Google account.</p>
        )}
      </Card>
      <Card className="space-y-2 p-4">
        <h2 className="font-heading text-lg font-semibold">Password</h2>
        {inDemo() ? (
          <NotInDemo what="account" />
        ) : profile.has_password ? (
          <Button onClick={() => setSheet("password")} data-testid="change-password">
            Change password
          </Button>
        ) : (
          <p className="text-sm text-muted">
            Your account signs in with Google. To add a password, use{" "}
            <Link to="/forgot" className="text-primary underline">
              Forgot password
            </Link>
            .
          </p>
        )}
      </Card>
      <Card className="space-y-2 p-4" id="payment-details">
        <h2 className="font-heading text-lg font-semibold">My payment details</h2>
        <PaymentDetails profile={profile} />
      </Card>
      <Card className="space-y-2 p-4">
        <h2 className="font-heading text-lg font-semibold">My own names and accounts</h2>
        <OwnNames />
      </Card>
      {me.ai && (
        <Card className="space-y-2 p-4" id="reading-receipts">
          <h2 className="font-heading text-lg font-semibold">Receipts and meal ideas</h2>
          <AiConsent />
        </Card>
      )}
      <Card className="space-y-2 p-4">
        <h2 className="font-heading text-lg font-semibold">Your data</h2>
        <p className="text-sm text-muted">A ZIP file with your groups, and the expenses, payments, recurring rules and budgets that involve you (JSON), and the receipts of those expenses.</p>
        <a href={apiUrl("/account/export")} download className="inline-flex min-h-11 w-full items-center justify-center rounded-md border border-line bg-card font-medium" data-testid="export-link">
          Download my data
        </a>
      </Card>
      <Card className="space-y-2 p-4">
        <h2 className="font-heading text-lg font-semibold">Delete account</h2>
        <p className="text-sm text-muted">Your groups shared with others keep every expense and balance; you stay in them as a former member.</p>
        {inDemo() ? (
          <NotInDemo what="account" />
        ) : (
          <Button variant="danger" className="w-full" onClick={() => setSheet("delete")} data-testid="delete-account">
            Delete my account
          </Button>
        )}
      </Card>
      <LegalLinks className="px-1" />
      {sheet === "email" && <ChangeEmailSheet onClose={close} />}
      {sheet === "password" && <ChangePasswordSheet onClose={close} />}
      {sheet === "delete" && <DeleteAccountSheet profile={profile} googleEnabled={me.google_enabled} onClose={close} />}
    </main>
  );
}

export function ChangeEmailForm({ onClose }: { onClose: () => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const send = useMutation({ mutationFn: () => api("POST", "/account/email", { new_email: email, password }) });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    send.mutate();
  };
  if (useMustConfirm()) return <ConfirmFirst to="change it. If the address is wrong, delete this account and sign up again" />;
  return (
    <>
    {send.isSuccess ? (
      <div className="space-y-4">
        <p className="text-md" role="status" data-testid="email-sent">
          Check your new inbox: we sent a link to {email.trim()}. It works for 1 hour. Your email changes when you open it.
        </p>
        <Button variant="primary" className="w-full" onClick={onClose}>
          Done
        </Button>
      </div>
    ) : (
      <form className="space-y-4" onSubmit={submit}>
        <Field label="New email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} data-testid="new-email-input" />
        <Field label="Current password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} data-testid="email-password-input" />
        {send.isError && <ErrorText>{errorText(send.error)}</ErrorText>}
        <Button type="submit" variant="primary" className="w-full" disabled={send.isPending}>
          {send.isPending ? "Sending…" : "Send confirmation link"}
        </Button>
      </form>
    )}
    </>
  );
}

function ChangeEmailSheet({ onClose }: { onClose: () => void }) {
  return (
    <Sheet title="Change email" onClose={onClose}>
      <ChangeEmailForm onClose={onClose} />
    </Sheet>
  );
}

export function ChangePasswordForm({ onClose }: { onClose: () => void }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const { data: me } = useMe();
  const change = useMutation({
    mutationFn: () => api("POST", "/account/password", { current_password: current, new_password: next }),
    onSuccess: () => void keepThisDevice(me),
  });
  const mismatch = passwordMismatch(next, again);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (mismatch || next !== again) return;
    change.mutate();
  };
  return (
    <>
    {change.isSuccess ? (
      <div className="space-y-4">
        <p className="text-md" role="status" data-testid="password-changed">
          Password changed. Your other devices are signed out.
        </p>
        <Button variant="primary" className="w-full" onClick={onClose}>
          Done
        </Button>
      </div>
    ) : (
      <form className="space-y-4" onSubmit={submit}>
        <Field label="Current password" type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} data-testid="current-password-input" />
        <Field label="New password" type="password" autoComplete="new-password" required value={next} onChange={(e) => setNext(e.target.value)} data-testid="new-password-input" />
        <Field label="New password again" type="password" autoComplete="new-password" required value={again} onChange={(e) => setAgain(e.target.value)} data-testid="new-password-again-input" />
        {mismatch && <ErrorText>The new passwords don't match.</ErrorText>}
        {change.isError && <ErrorText>{errorText(change.error)}</ErrorText>}
        <Button type="submit" variant="primary" className="w-full" disabled={change.isPending || mismatch}>
          {change.isPending ? "Saving…" : "Change password"}
        </Button>
      </form>
    )}
    </>
  );
}

function ChangePasswordSheet({ onClose }: { onClose: () => void }) {
  return (
    <Sheet title="Change password" onClose={onClose}>
      <ChangePasswordForm onClose={onClose} />
    </Sheet>
  );
}

export function DeleteAccountForm({ profile, googleEnabled }: { profile: Profile; googleEnabled: boolean; onClose?: () => void }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [word, setWord] = useState("");
  const [password, setPassword] = useState("");
  // Refetched on every opening: the confirm must name exactly what will go.
  const preview = useQuery({
    queryKey: ["account-delete-preview"],
    queryFn: () => api<DeletePreview>("GET", "/account/delete"),
    gcTime: 0,
  });
  const remove = useMutation({
    mutationFn: (idToken?: string) =>
      api<Me>("POST", "/account/delete", {
        confirm: word,
        ...(idToken ? { id_token: idToken } : { password }),
        solo_group_ids: (preview.data?.solo_groups ?? []).map((g) => g.id),
      }),
    onSuccess: async (next) => {
      try {
        // The server already removed this device's push rows; drop the browser's own copy.
        await (await currentSubscription())?.unsubscribe();
      } catch {
        // no worker / already gone
      }
      await forgetThisPerson();
      setLoginNotice("Your account was deleted.");
      // A /api/me fetch still in flight from before the delete would land afterwards with the
      // signed-in body and send the sign-in page on to /groups (seen in CI).
      await qc.cancelQueries({ queryKey: meKey });
      qc.setQueryData(meKey, next);
      navigate("/login", { replace: true });
      // After this page has unmounted: clearing first would refetch the preview it still shows.
      setTimeout(() => qc.removeQueries({ predicate: (q) => q.queryKey[0] !== meKey[0] }), 0);
    },
    onError: () => void preview.refetch(),
  });
  const ready = confirmWordTyped(word) && preview.data !== undefined;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (ready) remove.mutate(undefined);
  };
  return (
    <>
    <QueryState query={preview} label="what will be deleted">
      {(p) => (
        <form className="space-y-4" onSubmit={submit}>
          <ul className="list-disc space-y-1 pl-5 text-md" data-testid="delete-summary">
            {deleteSummary(p).map((line) => (
              <li key={line}>{line}</li>
            ))}
            <li>Your sign-in, devices and settings are removed. This can't be undone.</li>
          </ul>
          <Field label='Type "delete" to confirm' autoComplete="off" value={word} onChange={(e) => setWord(e.target.value)} data-testid="delete-word-input" />
          {profile.has_password ? (
            <Field label="Password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} data-testid="delete-password-input" />
          ) : (
            ready && (
              <div className="space-y-2">
                <p className="text-sm text-muted">Confirm with Google to delete this account.</p>
                <GoogleButton enabled={googleEnabled} onCredential={(t) => remove.mutate(t)} />
              </div>
            )
          )}
          {remove.isError && <ErrorText>{errorText(remove.error)}</ErrorText>}
          {profile.has_password && (
            <Button type="submit" variant="danger" className="w-full" disabled={!ready || remove.isPending} data-testid="delete-confirm">
              {remove.isPending ? "Deleting…" : "Delete my account"}
            </Button>
          )}
        </form>
      )}
    </QueryState>
    </>
  );
}

function DeleteAccountSheet({ profile, googleEnabled, onClose }: { profile: Profile; googleEnabled: boolean; onClose: () => void }) {
  return (
    <Sheet title="Delete account" onClose={onClose}>
      <DeleteAccountForm profile={profile} googleEnabled={googleEnabled} onClose={onClose} />
    </Sheet>
  );
}

/** 051: each person picks their own Home; their links move with them, nobody else's do. */
export function MainGroupCard({ profile, desktop = false }: { profile: Profile; desktop?: boolean }) {
  const client = useQueryClient();
  const groups = useQuery({ queryKey: ["groups"], queryFn: () => api<GroupSummary[]>("GET", "/groups/") });
  const [chosen, setChosen] = useState<GroupSummary | null>(null);
  const save = useMutation({
    mutationFn: (g: GroupSummary) => api<{ main_group_id: number }>("POST", `/groups/${g.id}/make-main`),
    onSuccess: () => {
      setChosen(null);
      void client.invalidateQueries();
    },
  });
  const rows = Array.isArray(groups.data) ? groups.data : [];
  const current = rows.find((g) => g.id === profile.main_group_id) ?? null;
  return (
    <Card className="space-y-2 p-4" id="main-group">
      <h2 className="font-heading text-lg font-semibold">Main group (Home)</h2>
      <QueryState query={groups} label="your groups">
        {() => (
          <label className="block space-y-1 text-sm">
            <span className="text-muted">Home Insights and budgets read this group and the groups linked to it.</span>
            <select
              data-testid="main-group-select"
              className="min-h-11 w-full rounded-md border border-line bg-card px-3 text-md"
              value={profile.main_group_id ?? ""}
              onChange={(e) => setChosen(rows.find((g) => String(g.id) === e.target.value) ?? null)}
            >
              {profile.main_group_id == null && <option value="">Choose a group</option>}
              {rows.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.name}
                </option>
              ))}
            </select>
          </label>
        )}
      </QueryState>
      {chosen && desktop && (
        // 055: the desktop Settings screen confirms in a Dialog, never a phone Sheet.
        <Dialog
          title="Change main group"
          confirmLabel={`Make ${chosen.name} my main group`}
          busy={save.isPending}
          onCancel={() => setChosen(null)}
          onConfirm={() => save.mutate(chosen)}
        >
          <p className="text-md" data-testid="main-group-sentence">
            {mainGroupSentence(chosen.name, current?.name ?? null)}
          </p>
          {save.isError && <ErrorText>{errorText(save.error)}</ErrorText>}
        </Dialog>
      )}
      {chosen && !desktop && (
        <Sheet title="Change main group" onClose={() => setChosen(null)}>
          <p className="text-md" data-testid="main-group-sentence">
            {mainGroupSentence(chosen.name, current?.name ?? null)}
          </p>
          {save.isError && <ErrorText>{errorText(save.error)}</ErrorText>}
          <Button variant="primary" className="w-full" disabled={save.isPending} onClick={() => save.mutate(chosen)} data-testid="main-group-confirm">
            Make {chosen.name} my main group
          </Button>
        </Sheet>
      )}
    </Card>
  );
}
