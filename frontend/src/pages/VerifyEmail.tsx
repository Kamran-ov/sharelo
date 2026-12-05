import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link, useParams } from "react-router-dom";

import { api, ApiError } from "../api";
import { meKey } from "../auth";
import Logo from "../components/Logo";
import { Card } from "../components/ui";

export const VERIFY_INVALID_TEXT = "This link has expired. Send a new one from Settings.";

export default function VerifyEmail() {
  const { token = "" } = useParams();
  const qc = useQueryClient();
  const verify = useMutation({
    mutationFn: () => api<{ email_verified: boolean }>("POST", "/auth/verify-email/confirm", { token }),
    onSuccess: () => qc.invalidateQueries({ queryKey: meKey }),
  });
  const { mutate } = verify;
  // Runs twice under StrictMode in dev; the server treats a second confirm as success.
  useEffect(() => mutate(), [mutate, token]);
  return (
    <main className="space-y-8 px-5 pb-8 pt-10">
      <div className="flex justify-center">
        <Logo size={48} wordmark />
      </div>
      <Card className="space-y-4 p-5">
        {verify.isSuccess ? (
          <h1 className="font-heading text-xl font-semibold">Email verified</h1>
        ) : verify.isError ? (
          <>
            <h1 className="font-heading text-xl font-semibold">Link not valid</h1>
            <p role="alert" className="text-md">
              {verify.error instanceof ApiError && verify.error.code !== "verify_link_invalid"
                ? verify.error.detail || verify.error.code
                : VERIFY_INVALID_TEXT}
            </p>
          </>
        ) : (
          <p className="text-md text-muted">Verifying…</p>
        )}
        <Link to="/groups" className="block min-h-11 py-2 text-center font-medium text-primary underline">
          Open Sharelo
        </Link>
      </Card>
    </main>
  );
}
