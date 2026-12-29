import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";

import { hasAccess, meKey, useMe } from "../auth";
import AuthForm from "../components/AuthForm";
import { LegalLinks } from "../components/LegalLinks";
import Logo from "../components/Logo";
import { OthersRows } from "../components/Waiting";
import { Card, LoadFailure } from "../components/ui";
import { clearLoginNotice, peekLoginNotice } from "../lib/account";
import { keepThisDevice } from "../lib/push";

export default function Login() {
  const meQuery = useMe();
  const me = meQuery.data;
  const qc = useQueryClient();
  const navigate = useNavigate();
  // 069: the home-screen shortcut goes on after signing in; every other page still leads to Groups.
  const from = (useLocation().state as { from?: string } | null)?.from;
  const next = from === "/add" ? "/add" : "/groups";
  // 085: "Create account" on the landing page and in the demo.
  const [creating] = useState(new URLSearchParams(useLocation().search).has("new"));
  const [notice] = useState(peekLoginNotice);
  useEffect(clearLoginNotice, []);
  if (me && hasAccess(me)) return <Navigate to={next} replace />;
  return (
    <main className="space-y-8 px-5 pb-8 pt-10">
      <div className="flex justify-center">
        <Logo size={48} wordmark />
      </div>
      {notice && (
        <p role="status" className="text-center text-md" data-testid="login-notice">
          {notice}
        </p>
      )}
      <OthersRows />
      {meQuery.isError && <LoadFailure label="the sign-in options" error={meQuery.error} retrying={meQuery.isFetching} onRetry={() => void meQuery.refetch()} />}
      <Card className="p-5">
        <AuthForm
          googleEnabled={me?.google_enabled ?? false}
          canRegister={me?.can_register ?? false}
          emailEnabled={me?.email_enabled ?? false}
          startCreating={creating}
          onSignedIn={(signedIn) => {
            qc.setQueryData(meKey, signedIn);
            void keepThisDevice(signedIn);
            navigate(next, { replace: true });
          }}
        />
      </Card>
      <LegalLinks className="text-center" />
    </main>
  );
}
