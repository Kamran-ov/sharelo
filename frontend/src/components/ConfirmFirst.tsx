import { useMutation } from "@tanstack/react-query";

import { api, ApiError, type Me } from "../api";
import { useMe } from "../auth";
import { Button, ErrorText } from "./ui";

/** 084: the account's address was never confirmed, and this server asks for it. Never true for a guest. */
export const mustConfirm = (me: Me | undefined) => me?.profile?.must_confirm ?? false;
export const useMustConfirm = () => mustConfirm(useMe().data);

export function useSendVerification() {
  const send = useMutation({ mutationFn: () => api<object>("POST", "/auth/verify-email/send") });
  const failed = send.error instanceof ApiError ? send.error : null;
  return { send, error: failed && (failed.code === "throttled" ? "Too many requests. Try again in an hour." : failed.detail || failed.code) };
}

/** Stands where the button would be, so nobody fills in a form that is refused in the end. */
export default function ConfirmFirst({ to }: { to: string }) {
  const { send, error } = useSendVerification();
  return (
    <div className="space-y-2 rounded-md bg-sunken p-3" role="note" data-testid="confirm-first">
      <p className="text-sm">Confirm your email first. Then you can {to}.</p>
      {send.isSuccess ? (
        <p role="status" className="text-sm font-medium">
          Sent. Check your inbox.
        </p>
      ) : (
        <Button className="text-sm" disabled={send.isPending} onClick={() => send.mutate()}>
          Send the mail again
        </Button>
      )}
      {error && <ErrorText>{error}</ErrorText>}
    </div>
  );
}
