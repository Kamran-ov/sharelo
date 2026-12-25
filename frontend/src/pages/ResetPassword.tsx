import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { api, ApiError, type Me } from "../api";
import { meKey } from "../auth";
import Logo from "../components/Logo";
import { Button, Card, ErrorText, Field } from "../components/ui";
import { keepThisDevice } from "../lib/push";

export const LINK_INVALID_TEXT = "This link has expired or was already used.";
export const MISMATCH_TEXT = "The two passwords are not the same.";

export default function ResetPassword() {
  const { uid = "", token = "" } = useParams();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [mismatch, setMismatch] = useState(false);
  const reset = useMutation({
    mutationFn: () => api<Me>("POST", "/auth/password-reset/confirm", { uid, token, new_password: password }),
    onSuccess: (me) => {
      qc.setQueryData(meKey, me);
      void keepThisDevice(me);
      navigate("/groups", { replace: true });
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (password !== again) {
      setMismatch(true);
      return;
    }
    setMismatch(false);
    reset.mutate();
  };
  const invalid = reset.error instanceof ApiError && reset.error.code === "reset_link_invalid";
  const error = mismatch
    ? MISMATCH_TEXT
    : reset.error instanceof ApiError && !invalid
      ? reset.error.detail || reset.error.code
      : null;
  return (
    <main className="space-y-8 px-5 pb-8 pt-10">
      <div className="flex justify-center">
        <Logo size={48} wordmark />
      </div>
      <Card className="space-y-4 p-5">
        {invalid ? (
          <>
            <h1 className="font-heading text-xl font-semibold">Link not valid</h1>
            <p role="alert" className="text-md">
              {LINK_INVALID_TEXT}
            </p>
            <Link to="/forgot" className="block min-h-11 py-2 text-center font-medium text-primary underline">
              Send a new link
            </Link>
          </>
        ) : (
          <form onSubmit={submit} className="space-y-3">
            <h1 className="font-heading text-xl font-semibold">Choose a new password</h1>
            <Field label="New password" type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
            <Field label="New password again" type="password" autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} required />
            {error && <ErrorText>{error}</ErrorText>}
            <Button variant="primary" type="submit" className="w-full" disabled={reset.isPending}>
              Save and sign in
            </Button>
          </form>
        )}
      </Card>
    </main>
  );
}
