import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { api, ApiError, type Me } from "../api";
import { meKey } from "../auth";
import GoogleButton from "./GoogleButton";
import { AcceptTerms } from "./LegalLinks";
import { Button, ErrorText, INPUT } from "./ui";

const input = `${INPUT} mt-1.5 h-[50px]`;
const primary = "min-h-14 w-full rounded-md bg-primary px-5 font-semibold text-on-primary hover:bg-primary-hover disabled:opacity-50";

export const REGISTRATION_CLOSED_TEXT = "Sign-up is closed. Ask for a group link to join.";

export const SIGN_UP_BY_MAIL_TEXT = "Sign-up now continues with a mail. Press Continue.";
export const EMAIL_DISABLED_TEXT = "This server sends no email. Choose a password here instead.";
export const TOO_MANY_SIGN_UPS_TEXT = "Too many requests. Try again in an hour.";

/** The server's rules changed since this page loaded: `/me` says what the form offers now. */
const STALE_FORM: Record<string, string> = {
  registration_closed: REGISTRATION_CLOSED_TEXT,
  sign_up_by_mail: SIGN_UP_BY_MAIL_TEXT,
  email_disabled: EMAIL_DISABLED_TEXT,
};

/** Sign-in / create-account form shared by the login page and the guest account sheet.
 * `canRegister` is the server's `me.can_register`; false = sign-in only. `emailEnabled` is
 * `me.email_enabled`: creating an account then asks for no password and continues in the inbox (075). */
export default function AuthForm({
  googleEnabled,
  canRegister,
  emailEnabled,
  startCreating = false,
  onSignedIn,
}: {
  googleEnabled: boolean;
  canRegister: boolean;
  emailEnabled: boolean;
  startCreating?: boolean;
  onSignedIn: (me: Me) => void;
}) {
  const qc = useQueryClient();
  const [wantsCreating, setCreating] = useState(startCreating);
  const creating = canRegister && wantsCreating;
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");

  const byMail = creating && emailEnabled;
  const [inbox, setInbox] = useState(false);

  const refresh = (err: unknown) => {
    if (err instanceof ApiError && err.code in STALE_FORM) void qc.invalidateQueries({ queryKey: meKey });
  };
  const signIn = useMutation({
    mutationFn: (req: { path: string; body: unknown }) => api<Me>("POST", req.path, req.body),
    onSuccess: onSignedIn,
    onError: refresh,
  });
  // The answer is the same for every address, so the page can only say "check your inbox".
  const askForMail = useMutation({
    mutationFn: () => api<object>("POST", "/auth/sign-up", { email, display_name: displayName }),
    onSuccess: () => setInbox(true),
    onError: refresh,
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (byMail) {
      signIn.reset();
      askForMail.mutate();
      return;
    }
    askForMail.reset();
    signIn.mutate(
      creating
        ? { path: "/auth/register", body: { email, password, display_name: displayName } }
        : { path: "/auth/login", body: { email, password } },
    );
  };
  const failed = askForMail.error ?? signIn.error;
  const error =
    failed instanceof ApiError
      ? (STALE_FORM[failed.code] ??
        (failed === askForMail.error && failed.code === "throttled" ? TOO_MANY_SIGN_UPS_TEXT : failed.detail || failed.code))
      : null;

  if (inbox)
    return (
      <div className="space-y-4">
        <h1 className="font-heading text-xl font-semibold">Check your inbox</h1>
        <p role="status" className="break-words text-md">
          We sent a mail to <strong>{email}</strong>. Open its link to choose a password. The link works for 24 hours.
        </p>
        <p className="text-sm text-muted">If you open it on another device, sign in here afterwards.</p>
        {error && <ErrorText>{error}</ErrorText>}
        <Button className="w-full" disabled={askForMail.isPending} onClick={() => askForMail.mutate()}>
          {askForMail.isPending ? "Sending…" : "Send again"}
        </Button>
        <Button
          variant="ghost"
          className="w-full"
          onClick={() => {
            askForMail.reset();
            setInbox(false);
          }}
        >
          Use another address
        </Button>
      </div>
    );

  return (
    <div className="space-y-4">
      <h1 className="font-heading text-xl font-semibold">{creating ? "Create account" : "Sign in"}</h1>
      <form onSubmit={submit} className="space-y-3">
        {creating && (
          <label className="block">
            <span className="text-sm text-muted">Your name</span>
            <input className={input} value={displayName} onChange={(e) => setDisplayName(e.target.value)} required />
          </label>
        )}
        <label className="block">
          <span className="text-sm text-muted">Email</span>
          <input className={input} type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </label>
        {byMail ? (
          <p className="text-sm text-muted">We send you a mail with a link. You choose your password there.</p>
        ) : (
          <label className="block">
            <span className="text-sm text-muted">Password</span>
            <input
              className={input}
              type="password"
              autoComplete={creating ? "new-password" : "current-password"}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </label>
        )}
        {!creating && (
          <Link to="/forgot" className="inline-block min-h-11 py-2 text-sm font-medium text-primary underline">
            Forgot password?
          </Link>
        )}
        {error && (
          <p role="alert" className="break-words text-sm text-danger">
            {error}
          </p>
        )}
        {creating && <AcceptTerms />}
        <button type="submit" className={primary} disabled={signIn.isPending || askForMail.isPending}>
          {byMail ? "Continue" : creating ? "Create account" : "Sign in"}
        </button>
      </form>
      <GoogleButton enabled={googleEnabled} onCredential={(id_token) => signIn.mutate({ path: "/auth/google", body: { id_token } })} />
      {canRegister && (
        <button
          type="button"
          className="min-h-11 w-full font-medium text-primary underline"
          onClick={() => {
            setCreating(!creating);
            signIn.reset();
            askForMail.reset();
          }}
        >
          {creating ? "I already have an account" : "Create account"}
        </button>
      )}
    </div>
  );
}
