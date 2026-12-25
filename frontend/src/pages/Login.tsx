import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";

import { hasAccess, meKey, useMe } from "../auth";
import AuthForm from "../components/AuthForm";
import Logo from "../components/Logo";
import { Card, LoadFailure } from "../components/ui";
import { clearLoginNotice, peekLoginNotice } from "../lib/account";
import { keepThisDevice } from "../lib/push";

export default function Login() {
  const meQuery = useMe();
  const me = meQuery.data;
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [notice] = useState(peekLoginNotice);
  useEffect(clearLoginNotice, []);
  if (me && hasAccess(me)) return <Navigate to="/groups" replace />;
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
      {meQuery.isError && <LoadFailure label="the sign-in options" error={meQuery.error} retrying={meQuery.isFetching} onRetry={() => void meQuery.refetch()} />}
      <Card className="p-5">
        <AuthForm
          googleEnabled={me?.google_enabled ?? false}
          canRegister={me?.can_register ?? false}
          onSignedIn={(next) => {
            qc.setQueryData(meKey, next);
            void keepThisDevice(next);
            navigate("/groups", { replace: true });
          }}
        />
      </Card>
    </main>
  );
}
