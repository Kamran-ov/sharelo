import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useSyncExternalStore } from "react";
import { Link } from "react-router-dom";

import { api, ApiError, type Me } from "../api";
import { useMe } from "../auth";
import { demoAddress, FRONT_PAGE, hasEnded, inDemo, NOT_IN_DEMO, onDemoEnd, SIGN_UP } from "../lib/demo";
import { clearDevice } from "../lib/outbox";
import Icon from "./Icon";
import Logo from "./Logo";
import { stamp } from "./Offline";
import { Button, Card, ErrorText } from "./ui";

const LINK = "inline-flex min-h-11 items-center font-semibold text-primary underline";
const BUTTON = "inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-md border border-line bg-card px-4 font-medium";

/** On top of every page of a demo (085). */
export function DemoBar() {
  const { data: me } = useMe();
  if (!inDemo()) return null;
  const ends = me?.demo?.ends_at;
  return (
    <div role="region" aria-label="Demo" data-testid="demo-bar" className="flex flex-wrap items-center justify-center gap-x-3 bg-highlight-soft px-2 text-sm text-ink">
      <p className="py-1">
        <strong className="font-semibold">Demo</strong> · Invented data{ends ? ` until ${stamp(Date.parse(ends))}` : ""}
      </p>
      {me?.can_register && (
        <a href={SIGN_UP} className={LINK}>
          Create account
        </a>
      )}
    </div>
  );
}

/** Stands where a button or form would be that a demo cannot use. */
export function NotInDemo({ what }: { what: keyof typeof NOT_IN_DEMO }) {
  const { data: me } = useMe();
  return (
    <div role="note" data-testid="not-in-demo" className="space-y-1 rounded-md bg-sunken p-3 text-sm">
      <p>{NOT_IN_DEMO[what]}</p>
      {me?.can_register && (
        <a href={SIGN_UP} className={LINK}>
          Create account
        </a>
      )}
    </div>
  );
}

/** A whole page that a demo does not have: the import pages. */
export function NoImportInDemo() {
  return (
    <main className="space-y-4 px-5 pb-8 pt-5" data-desktop-screen="import">
      <header className="flex items-center gap-2">
        <Link to="/groups" aria-label="Back to groups" className="flex size-11 items-center justify-center rounded-md text-muted">
          <Icon name="chevronLeft" />
        </Link>
        <h1 className="font-heading text-xl font-semibold">Import</h1>
      </header>
      <NotInDemo what="import" />
    </main>
  );
}

/** Instead of "Sign out": there is nobody to sign out, and the demo is still there when they come back. */
export const leaveDemo = () => window.location.assign(FRONT_PAGE);

export const useDemoEnded = () => useSyncExternalStore(onDemoEnd, hasEnded);

export function DemoEnded() {
  useEffect(() => void clearDevice().catch(() => undefined), []);
  // Asked of the real app: this demo has nobody to answer any more.
  // load-state: without an answer there is simply no button.
  const real = useQuery({
    queryKey: ["outside-the-demo"],
    queryFn: async () => (await (await fetch("/api/me")).json()) as Me, // demo-exempt: the real app
  });
  const again = useMutation({
    mutationFn: () => api<{ group_id: number | null }>("POST", "/demo/start"),
    onSuccess: ({ group_id }) => window.location.assign(demoAddress(group_id)),
  });
  return (
    <main className="mx-auto max-w-(--auth-width) space-y-6 px-5 pt-10" data-testid="demo-ended" data-desktop-screen="demo-ended">
      <div className="flex justify-center">
        <Logo size={48} wordmark />
      </div>
      <Card className="space-y-4 p-5">
        <h1 className="font-heading text-xl font-semibold">This demo has ended</h1>
        <p className="text-md">A demo lasts 24 hours. Then everything in it is deleted.</p>
        <Button variant="primary" className="w-full" disabled={again.isPending || again.isSuccess} onClick={() => again.mutate()}>
          {again.isPending ? "Preparing the demo…" : "Start a new one"}
        </Button>
        {again.isError && <ErrorText>{again.error instanceof ApiError ? again.error.detail : "Try again."}</ErrorText>}
        {real.data?.can_register && (
          <a href={SIGN_UP} className={BUTTON}>
            <Icon name="user" size={18} /> Create account
          </a>
        )}
        <a href={FRONT_PAGE} className={LINK}>
          What is Sharelo?
        </a>
      </Card>
    </main>
  );
}
