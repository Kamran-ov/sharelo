import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";

import { api, type Me } from "../api";
import { meKey, useMe } from "../auth";
import GoogleButton from "../components/GoogleButton";
import Icon from "../components/Icon";
import Sheet from "../components/Sheet";
import { Button, Card, ErrorText, Field, LoadingBlock, QueryState } from "../components/ui";
import { confirmWordTyped, deleteSummary, errorText, passwordMismatch, setLoginNotice, type DeletePreview } from "../lib/account";
import { currentSubscription } from "../lib/push";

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
      <Card className="space-y-2 p-4">
        <h2 className="font-heading text-lg font-semibold">Email</h2>
        <p className="break-all text-md" data-testid="account-email">
          {profile.email}
        </p>
        {profile.has_password ? (
          <Button onClick={() => setSheet("email")} data-testid="change-email">
            Change email
          </Button>
        ) : (
          <p className="text-sm text-muted">Your account signs in with Google, so its email follows your Google account.</p>
        )}
      </Card>
      <Card className="space-y-2 p-4">
        <h2 className="font-heading text-lg font-semibold">Password</h2>
        {profile.has_password ? (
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
      <Card className="space-y-2 p-4">
        <h2 className="font-heading text-lg font-semibold">Your data</h2>
        <p className="text-sm text-muted">A JSON file with your groups, and the expenses, payments, recurring rules and budgets that involve you.</p>
        <a href="/api/account/export" download className="inline-flex min-h-11 w-full items-center justify-center rounded-md border border-line bg-card font-medium" data-testid="export-link">
          Download my data
        </a>
      </Card>
      <Card className="space-y-2 p-4">
        <h2 className="font-heading text-lg font-semibold">Delete account</h2>
        <p className="text-sm text-muted">Your groups shared with others keep every expense and balance; you stay in them as a former member.</p>
        <Button variant="danger" className="w-full" onClick={() => setSheet("delete")} data-testid="delete-account">
          Delete my account
        </Button>
      </Card>
      {sheet === "email" && <ChangeEmailSheet onClose={close} />}
      {sheet === "password" && <ChangePasswordSheet onClose={close} />}
      {sheet === "delete" && <DeleteAccountSheet profile={profile} googleEnabled={me.google_enabled} onClose={close} />}
    </main>
  );
}

function ChangeEmailSheet({ onClose }: { onClose: () => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const send = useMutation({ mutationFn: () => api("POST", "/account/email", { new_email: email, password }) });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    send.mutate();
  };
  return (
    <Sheet title="Change email" onClose={onClose}>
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
    </Sheet>
  );
}

function ChangePasswordSheet({ onClose }: { onClose: () => void }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const change = useMutation({
    mutationFn: () => api("POST", "/account/password", { current_password: current, new_password: next }),
  });
  const mismatch = passwordMismatch(next, again);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (mismatch || next !== again) return;
    change.mutate();
  };
  return (
    <Sheet title="Change password" onClose={onClose}>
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
    </Sheet>
  );
}

function DeleteAccountSheet({ profile, googleEnabled, onClose }: { profile: Profile; googleEnabled: boolean; onClose: () => void }) {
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
    <Sheet title="Delete account" onClose={onClose}>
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
    </Sheet>
  );
}
