import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { Link, useParams } from "react-router-dom";

import { api, ApiError } from "../api";
import { meKey } from "../auth";
import Logo from "../components/Logo";
import { Card } from "../components/ui";
import { CHANGE_INVALID_TEXT } from "../lib/account";

export default function ConfirmEmail() {
  const { token = "" } = useParams();
  const qc = useQueryClient();
  const confirm = useMutation({
    mutationFn: () => api<{ email: string }>("POST", "/auth/email-change/confirm", { token }),
    onSuccess: () => qc.invalidateQueries({ queryKey: meKey }),
  });
  const { mutate } = confirm;
  // Once per token: unlike verify, a second confirm of the same link is refused by the server.
  const sent = useRef<string | null>(null);
  useEffect(() => {
    if (sent.current === token) return;
    sent.current = token;
    mutate();
  }, [mutate, token]);
  return (
    <main className="space-y-8 px-5 pb-8 pt-10">
      <div className="flex justify-center">
        <Logo size={48} wordmark />
      </div>
      <Card className="space-y-4 p-5">
        {confirm.isSuccess ? (
          <>
            <h1 className="font-heading text-xl font-semibold">Email changed</h1>
            <p className="text-md" data-testid="new-email">
              Your email is now {confirm.data.email}. Sign in with it from now on.
            </p>
          </>
        ) : confirm.isError ? (
          <>
            <h1 className="font-heading text-xl font-semibold">Link not valid</h1>
            <p role="alert" className="text-md">
              {confirm.error instanceof ApiError && confirm.error.code !== "email_change_link_invalid"
                ? confirm.error.detail || confirm.error.code
                : CHANGE_INVALID_TEXT}
            </p>
          </>
        ) : (
          <p className="text-md text-muted">Changing your email…</p>
        )}
        <Link to="/groups" className="block min-h-11 py-2 text-center font-medium text-primary underline">
          Open Sharelo
        </Link>
      </Card>
    </main>
  );
}
