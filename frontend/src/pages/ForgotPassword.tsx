import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { api, ApiError } from "../api";
import { useMe } from "../auth";
import Logo from "../components/Logo";
import { Button, Card, ErrorText, Field } from "../components/ui";

export const TOO_MANY_TEXT = "Too many requests. Try again in an hour.";
export const NO_EMAIL_SERVICE_TEXT = "This server has no email service set up; the link was written to the server log.";

export default function ForgotPassword() {
  const { data: me } = useMe();
  const [email, setEmail] = useState("");
  const ask = useMutation({ mutationFn: () => api<object>("POST", "/auth/password-reset", { email }) });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    ask.mutate();
  };
  const error =
    ask.error instanceof ApiError ? (ask.error.code === "throttled" ? TOO_MANY_TEXT : ask.error.detail || ask.error.code) : null;
  return (
    <main className="space-y-8 px-5 pb-8 pt-10">
      <div className="flex justify-center">
        <Logo size={48} wordmark />
      </div>
      <Card className="space-y-4 p-5">
        {ask.isSuccess ? (
          <>
            <h1 className="font-heading text-xl font-semibold">Check your inbox</h1>
            <p className="break-words text-md">
              If an account exists for <strong>{email}</strong>, we sent a link to choose a new password. It works for 1 hour.
            </p>
            {me && !me.email_enabled && <p className="text-sm text-muted">{NO_EMAIL_SERVICE_TEXT}</p>}
          </>
        ) : (
          <form onSubmit={submit} className="space-y-3">
            <h1 className="font-heading text-xl font-semibold">Forgot password?</h1>
            <p className="text-sm text-muted">Enter your email and we'll send you a link to choose a new password.</p>
            <Field label="Email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
            {error && <ErrorText>{error}</ErrorText>}
            <Button variant="primary" type="submit" className="w-full" disabled={ask.isPending}>
              Send link
            </Button>
          </form>
        )}
        <Link to="/login" className="block min-h-11 py-2 text-center font-medium text-primary underline">
          Back to sign in
        </Link>
      </Card>
    </main>
  );
}
