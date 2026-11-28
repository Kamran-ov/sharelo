import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { api, ApiError, type Me } from "../api";
import { meKey } from "../auth";
import GoogleButton from "./GoogleButton";
import { INPUT } from "./ui";

const input = `${INPUT} mt-1.5 h-[50px]`;
const primary = "min-h-14 w-full rounded-md bg-primary px-5 font-semibold text-on-primary hover:bg-primary-hover disabled:opacity-50";

export const REGISTRATION_CLOSED_TEXT = "Sign-up is closed. Ask for a group link to join.";

/** Sign-in / create-account form shared by the login page and the guest account sheet.
 * `canRegister` is the server's `me.can_register`; false = sign-in only. */
export default function AuthForm({
  googleEnabled,
  canRegister,
  startCreating = false,
  onSignedIn,
}: {
  googleEnabled: boolean;
  canRegister: boolean;
  startCreating?: boolean;
  onSignedIn: (me: Me) => void;
}) {
  const qc = useQueryClient();
  const [wantsCreating, setCreating] = useState(startCreating);
  const creating = canRegister && wantsCreating;
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");

  const signIn = useMutation({
    mutationFn: (req: { path: string; body: unknown }) => api<Me>("POST", req.path, req.body),
    onSuccess: onSignedIn,
    // The switch may have closed since this page loaded: refresh what the form offers.
    onError: (err) => {
      if (err instanceof ApiError && err.code === "registration_closed") void qc.invalidateQueries({ queryKey: meKey });
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    signIn.mutate(
      creating
        ? { path: "/auth/register", body: { email, password, display_name: displayName } }
        : { path: "/auth/login", body: { email, password } },
    );
  };
  const error =
    signIn.error instanceof ApiError
      ? signIn.error.code === "registration_closed"
        ? REGISTRATION_CLOSED_TEXT
        : signIn.error.detail || signIn.error.code
      : null;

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
        <button type="submit" className={primary} disabled={signIn.isPending}>
          {creating ? "Create account" : "Sign in"}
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
          }}
        >
          {creating ? "I already have an account" : "Create account"}
        </button>
      )}
    </div>
  );
}
