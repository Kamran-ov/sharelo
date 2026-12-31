import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { api, type Me } from "../api";
import { useMe } from "../auth";
import { groupedIban, said, type PaymentDetails as Details } from "../lib/pay";
import ConfirmFirst from "./ConfirmFirst";
import GoogleButton from "./GoogleButton";
import { Button, ErrorText, Field, QueryState } from "./ui";
import { inDemo } from "../lib/demo";
import { NotInDemo } from "./Demo";

type Profile = NonNullable<Me["profile"]>;
const KEY = ["payment-details"] as const;

export const WHO_SEES_THEM = "Only somebody who owes you money in a group sees these, when they tap Pay. That can be a guest without an account.";

const NAMES: [keyof Details, string, string][] = [
  ["revolut", "Revolut name (Revtag)", "Without revolut.me, for example joris7"],
  ["wise", "Wise name (Wisetag)", "The name after the @"],
  ["paypal", "PayPal.Me name", "The part after paypal.me/"],
];

/** Account › My payment details (083), the same form on both layouts. */
export default function PaymentDetails({ profile }: { profile: Profile }) {
  const details = useQuery({ queryKey: KEY, queryFn: () => api<Details>("GET", "/account/payment-details"), gcTime: 0, enabled: !inDemo() });
  return (
    <div className="space-y-3">
      <p className="text-sm text-muted">{WHO_SEES_THEM}</p>
      {inDemo() ? <NotInDemo what="payment" /> : profile.must_confirm ? <ConfirmFirst to="store payment details" /> : <QueryState query={details} label="your payment details">
        {(d) => <Form saved={d} profile={profile} />}
      </QueryState>}
    </div>
  );
}

function Form({ saved, profile }: { saved: Details; profile: Profile }) {
  const qc = useQueryClient();
  const { data: me } = useMe();
  const shown = (d: Details): Details => ({ ...d, iban: groupedIban(d.iban) });
  const [typed, setTyped] = useState(() => shown(saved));
  const [password, setPassword] = useState("");
  const before = shown(saved);
  const changes = Object.fromEntries(Object.entries(typed).filter(([k, v]) => v !== before[k as keyof Details]));
  const dirty = Object.keys(changes).length > 0;
  const save = useMutation({
    mutationFn: (idToken?: string) => api<Details>("PATCH", "/account/payment-details", { ...changes, ...(idToken ? { id_token: idToken } : { password }) }),
    onSuccess: (now) => {
      qc.setQueryData(KEY, now);
      setTyped(shown(now));
      setPassword("");
    },
  });
  const set = (key: keyof Details) => (e: { target: { value: string } }) => {
    if (save.isSuccess) save.reset();
    setTyped((t) => ({ ...t, [key]: e.target.value }));
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (dirty && profile.has_password) save.mutate(undefined);
  };
  const common = { autoComplete: "off", autoCapitalize: "none", spellCheck: false } as const;
  return (
    <form className="space-y-3" onSubmit={submit} data-testid="payment-details">
      {NAMES.map(([key, label, hint]) => (
        <Field key={key} label={label} hint={hint} {...common} value={typed[key]} onChange={set(key)} data-testid={`pay-detail-${key}`} />
      ))}
      <Field label="IBAN" {...common} value={typed.iban} onChange={set("iban")} data-testid="pay-detail-iban" />
      <Field label="Account holder" hint="As the bank writes it" autoComplete="off" value={typed.iban_holder} onChange={set("iban_holder")} data-testid="pay-detail-iban_holder" />
      {dirty && profile.has_password && (
        <>
          <Field
            label="Current password"
            hint="Needed for every change, because a changed IBAN sends your money to somebody else."
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            data-testid="pay-detail-password"
          />
          <Button type="submit" variant="primary" className="w-full" disabled={save.isPending || password === ""}>
            {save.isPending ? "Saving…" : "Save payment details"}
          </Button>
        </>
      )}
      {dirty && !profile.has_password && (
        <div className="space-y-2">
          <p className="text-sm text-muted">Confirm with Google to save. Every change needs it, because a changed IBAN sends your money to somebody else.</p>
          <GoogleButton enabled={me?.google_enabled ?? false} onCredential={(token) => save.mutate(token)} />
        </div>
      )}
      {save.isError && <ErrorText>{said(save.error)}</ErrorText>}
      {save.isSuccess && !dirty && (
        <p role="status" className="text-sm text-owed" data-testid="payment-details-saved">
          Saved.{me?.email_enabled ? ` We sent an email about it to ${profile.email}.` : ""}
        </p>
      )}
    </form>
  );
}
