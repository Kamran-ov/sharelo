// Ticket 055 §3: the account sections of the desktop Settings screen. The forms are the phone
// Account page's (extracted from its sheets), shown inline: no phone Sheet on desktop.
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import type { Me } from "../../api";
import { LegalLinks } from "../../components/LegalLinks";
import OwnNames from "../../components/OwnNames";
import PaymentDetails from "../../components/PaymentDetails";
import { AiConsent } from "../../components/ReadReceipt";
import { Button } from "../../components/ui";
import { ChangeEmailForm, ChangePasswordForm, DeleteAccountForm, MainGroupCard } from "../../pages/Account";
import { SectionHead } from "./RuleSections";
import { apiUrl, inDemo } from "../../lib/demo";
import { NotInDemo } from "../../components/Demo";

type Profile = NonNullable<Me["profile"]>;

const BOX = "max-w-xl space-y-3 rounded-card border border-line bg-card p-4";

/** A form that resets after "Done": a fresh key remounts it empty. */
function Resettable({ render }: { render: (done: () => void) => ReactNode }) {
  const [round, setRound] = useState(0);
  return <div key={round}>{render(() => setRound((r) => r + 1))}</div>;
}

/** `reads`: this person can use Claude (095, 096). */
export function AccountSection({ profile, reads = false }: { profile: Profile; reads?: boolean }) {
  return (
    <div className="space-y-4">
      <SectionHead title="Account" />
      <div className={BOX}>
        <h3 className="font-heading text-md font-semibold">Email</h3>
        <p className="break-all text-md" data-testid="account-email">
          {profile.email}
        </p>
        {inDemo() ? (
          <NotInDemo what="account" />
        ) : profile.has_password ? (
          <Resettable render={(done) => <ChangeEmailForm onClose={done} />} />
        ) : (
          <p className="text-sm text-muted">Your account signs in with Google, so its email follows your Google account.</p>
        )}
      </div>
      <div className={BOX}>
        <h3 className="font-heading text-md font-semibold">Password</h3>
        {inDemo() ? (
          <NotInDemo what="account" />
        ) : profile.has_password ? (
          <Resettable render={(done) => <ChangePasswordForm onClose={done} />} />
        ) : (
          <p className="text-sm text-muted">
            Your account signs in with Google. To add a password, use{" "}
            <Link to="/forgot" className="text-primary underline">
              Forgot password
            </Link>
            .
          </p>
        )}
      </div>
      <div className={BOX}>
        <h3 className="font-heading text-md font-semibold">My own names and accounts</h3>
        <OwnNames />
      </div>
      {reads && (
        <div className={BOX} id="reading-receipts">
          <h3 className="font-heading text-md font-semibold">Receipts and meal ideas</h3>
          <AiConsent />
        </div>
      )}
      <LegalLinks />
    </div>
  );
}

export function PaymentDetailsSection({ profile }: { profile: Profile }) {
  return (
    <div className="space-y-4">
      <SectionHead title="My payment details" />
      <div className={BOX}>
        <PaymentDetails profile={profile} />
      </div>
    </div>
  );
}

export function MainGroupSection({ profile }: { profile: Profile }) {
  return (
    <div className="max-w-xl space-y-4">
      <SectionHead title="Main group" />
      <MainGroupCard profile={profile} desktop />
    </div>
  );
}

export function ExportSection() {
  return (
    <div className="space-y-4">
      <SectionHead title="Data export">A ZIP file with your groups, and the expenses, payments, recurring rules and budgets that involve you (JSON), and the receipts of those expenses.</SectionHead>
      <a href={apiUrl("/account/export")} download className="inline-flex min-h-10 items-center rounded-md border border-line bg-card px-4 font-medium" data-testid="export-link">
        Download my data
      </a>
    </div>
  );
}

export function DangerSection({ profile, googleEnabled }: { profile: Profile; googleEnabled: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="space-y-4">
      <SectionHead title="Danger zone">Your groups shared with others keep every expense and balance; you stay in them as a former member.</SectionHead>
      <div className="max-w-xl space-y-3 rounded-card border border-danger bg-card p-4">
        <h3 className="font-heading text-md font-semibold text-danger">Delete account</h3>
        {inDemo() ? (
          <NotInDemo what="account" />
        ) : open ? (
          // mounted only when asked for: it reads what will be deleted on every opening (043)
          <>
            <DeleteAccountForm profile={profile} googleEnabled={googleEnabled} />
            <Button onClick={() => setOpen(false)}>Cancel</Button>
          </>
        ) : (
          <Button variant="danger" onClick={() => setOpen(true)} data-testid="delete-account">
            Delete my account
          </Button>
        )}
      </div>
    </div>
  );
}
