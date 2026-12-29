import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { api, ApiError, type SignUpResult } from "../api";
import { meKey } from "../auth";
import { REGISTRATION_CLOSED_TEXT } from "../components/AuthForm";
import { AcceptTerms } from "../components/LegalLinks";
import Logo from "../components/Logo";
import { Button, Card, ErrorText, Field } from "../components/ui";
import { keepThisDevice } from "../lib/push";

export const SIGN_UP_LINK_INVALID_TEXT = "This link is not valid or older than 24 hours.";
export const SIGN_UP_TAKEN_TEXT = "This address already has an account.";

/** Where the server says the new person belongs: their group, the invitation, or the groups list. */
export function signUpDestination(done: Pick<SignUpResult, "group_id" | "join_token">): string {
  if (done.group_id !== null) return `/g/${done.group_id}/expenses`;
  if (done.join_token !== null) return `/join/${encodeURIComponent(done.join_token)}`;
  return "/groups";
}

/** The link of the sign-up mail (075): only saving a password creates the account, so a mail scanner that opens it does nothing. */
export default function FinishSignUp() {
  const { token = "" } = useParams();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [password, setPassword] = useState("");
  const finish = useMutation({
    mutationFn: () => api<SignUpResult>("POST", "/auth/sign-up/confirm", { token, password }),
    onSuccess: async (done) => {
      qc.setQueryData(meKey, done.me);
      void keepThisDevice(done.me);
      // Somebody else, or a guest, may have used this browser until now.
      await qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== meKey[0] });
      navigate(signUpDestination(done), { replace: true });
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    finish.mutate();
  };
  const failed = finish.error instanceof ApiError ? finish.error : null;
  const link = "block min-h-11 py-2 text-center font-medium text-primary underline";
  return (
    <main className="space-y-8 px-5 pb-8 pt-10">
      <div className="flex justify-center">
        <Logo size={48} wordmark />
      </div>
      <Card className="space-y-4 p-5">
        {failed?.code === "sign_up_link_invalid" ? (
          <>
            <h1 className="font-heading text-xl font-semibold">Link not valid</h1>
            <p role="alert" className="text-md">
              {SIGN_UP_LINK_INVALID_TEXT}
            </p>
            <Link to="/login" className={link}>
              Start again
            </Link>
          </>
        ) : failed?.code === "email_taken" ? (
          <>
            <h1 className="font-heading text-xl font-semibold">Account already created</h1>
            <p role="alert" className="text-md">
              {SIGN_UP_TAKEN_TEXT}
            </p>
            <Link to="/login" className={link}>
              Sign in
            </Link>
          </>
        ) : (
          <form onSubmit={submit} className="space-y-3">
            <h1 className="font-heading text-xl font-semibold">Choose a password</h1>
            <p className="text-sm text-muted">This finishes your Sharelo account.</p>
            <Field label="Password" type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
            {failed && <ErrorText>{failed.code === "registration_closed" ? REGISTRATION_CLOSED_TEXT : failed.detail || failed.code}</ErrorText>}
            <AcceptTerms />
            <Button variant="primary" type="submit" className="w-full" disabled={finish.isPending}>
              Create account
            </Button>
          </form>
        )}
      </Card>
    </main>
  );
}
