import { useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { api, ApiError, type GroupDetail, type SettlementRow, type Transfer } from "../api";
import { useMe } from "../auth";
import { localToday } from "../lib/dates";
import { formatMoney } from "../lib/money";
import { groupedIban, qrPath, said, SERVICE_NAME, type PayOut } from "../lib/pay";
import { askLater, type PayQuestion } from "../lib/payQuestion";
import { copyText } from "../lib/share";
import type { SettleDefaults } from "../pages/useSettleForm";
import { PayAnswer } from "./PayQuestion";
import { Button, Card, LoadFailure, LoadingBlock } from "./ui";

/** "34.20": what a bank's amount field takes, so without the comma of the app's own format. */
const plainAmount = (cents: number) => formatMoney(cents).replace(/,/g, "");

/** A value and its Copy button. Where copying is refused, the value is selected for copying by hand. */
export function CopyRow({ label, value, copy = value, onCopy }: { label: string; value: string; copy?: string; onCopy?: () => void }) {
  const [state, setState] = useState<"copied" | "by hand" | null>(null);
  const text = useRef<HTMLSpanElement>(null);
  const run = () => {
    onCopy?.();
    void copyText(copy).then((ok) => {
      setState(ok ? "copied" : "by hand");
      if (!ok && text.current) window.getSelection()?.selectAllChildren(text.current);
    });
  };
  return (
    <div className="flex items-center justify-between gap-3 py-1">
      <div className="min-w-0">
        <p className="text-sm text-muted">{label}</p>
        <span ref={text} className="break-words font-medium" data-testid={`copy-value-${label}`}>
          {value}
        </span>
        {state === "by hand" && (
          <p role="status" className="text-sm text-muted">
            Copying is not allowed here. The text is selected.
          </p>
        )}
      </div>
      <Button className="min-h-11 shrink-0" aria-label={`Copy ${label}`} onClick={run}>
        {state === "copied" ? "Copied" : "Copy"}
      </Button>
    </div>
  );
}

const QUIET = 4; // the standard's empty margin, without which phones do not find the code

/** Always dark on light, also in dark mode. */
function QrCode({ rows, label }: { rows: string[]; label: string }) {
  const size = rows.length + 2 * QUIET;
  return (
    <svg role="img" aria-label={label} viewBox={`${-QUIET} ${-QUIET} ${size} ${size}`} shapeRendering="crispEdges" className="mx-auto w-full max-w-[280px] rounded-sm bg-qr-light text-qr-dark" data-testid="pay-qr">
      <path d={qrPath(rows)} fill="currentColor" />
    </svg>
  );
}

/**
 * Paying somebody I owe (083), in the phone's sheet and the desktop's panel. Everything here only opens, copies or
 * shows; from the first of these on it asks whether the payment was made.
 */
export default function Pay({
  group,
  transfer,
  onRecorded,
  onOther,
  onClose,
}: {
  group: GroupDetail;
  transfer: Transfer;
  onRecorded: (row: SettlementRow) => void;
  onOther: (d: SettleDefaults) => void;
  onClose: () => void;
}) {
  const { data: me } = useMe();
  // The question stands in the card that was used, so it is where the person looks when they come back.
  const [asked, setAsked] = useState<{ by: string; q: PayQuestion } | null>(null);
  const [showQr, setShowQr] = useState(false);
  // Somebody else's bank details: asked for on every opening and forgotten with it.
  const pay = useQuery({
    queryKey: ["pay", group.id, transfer.to_member],
    queryFn: () => api<PayOut>("GET", `/groups/${group.id}/pay/${transfer.to_member}/`),
    gcTime: 0,
    staleTime: Infinity,
    refetchOnMount: "always",
    refetchOnWindowFocus: false,
  });

  // What is on the screen stays there: the person may come back from the bank's app to a debt somebody just settled.
  if (pay.data === undefined) {
    if (pay.error instanceof ApiError && pay.error.code === "no_debt") return <p className="break-words">{said(pay.error)}</p>;
    if (pay.isError) return <LoadFailure label="how to pay" error={pay.error} retrying={pay.isFetching} onRetry={() => void pay.refetch()} />;
    return <LoadingBlock label="how to pay" />;
  }
  const p = pay.data;
  const ask = (by: string) => () => {
    const q: PayQuestion = {
      profile: me?.profile?.id ?? null,
      groupId: group.id,
      groupName: group.name,
      from: transfer.from_member,
      to: p.to_member,
      name: p.name,
      cents: p.amount_cents,
      currency: p.currency,
      after: p.after,
      date: localToday(),
      at: Date.now(),
    };
    askLater(q);
    setAsked({ by, q });
  };
  const answer = (by: string) =>
    asked?.by === by && (
      <div className="rounded-md bg-sunken p-4">
        <PayAnswer question={asked.q} onDone={(row) => (row ? onRecorded(row) : onClose())} onOther={onOther} />
      </div>
    );
  const amount = `${formatMoney(p.amount_cents)} ${p.currency}`;
  const nothing = p.services.length === 0 && p.bank === null; // load-state: a failed read has returned above

  return (
    <div className="space-y-4" data-testid="pay">
      <p className="break-words font-heading text-xl font-semibold" data-testid="pay-amount">
        {amount} to {p.name}
      </p>
      {nothing ? (
        <div className="space-y-3">
          <p className="break-words text-muted">{p.name} has not added payment details. Pay as you agreed, then record it here.</p>
          {!asked && (
            <Button className="w-full" onClick={ask("nothing")}>
              I have paid
            </Button>
          )}
          {answer("nothing")}
        </div>
      ) : (
        <Card className="px-4 py-2">
          <CopyRow label="Amount" value={amount} copy={plainAmount(p.amount_cents)} />
        </Card>
      )}
      {p.services.map((s) => (
        <Card key={s.service} className="space-y-2 p-4" data-testid={`pay-${s.service}`}>
          <h3 className="font-heading text-md font-semibold">{SERVICE_NAME[s.service]}</h3>
          {s.url !== null ? (
            <>
              <a
                href={s.url}
                target="_blank"
                rel="noopener noreferrer"
                className="flex min-h-11 w-full items-center justify-center rounded-md bg-primary px-4 font-semibold text-on-primary"
                onClick={() => {
                  if (!s.amount_in_link) void copyText(plainAmount(p.amount_cents));
                  ask(s.service)();
                }}
              >
                Open {SERVICE_NAME[s.service]}
              </a>
              <p className="break-words text-sm text-muted">
                {s.amount_in_link ? `Opens ${s.name} with ${amount} filled in.` : `Opens ${s.name}. The amount is copied; paste it there.`} Check the name before you pay.
              </p>
            </>
          ) : (
            <>
              <CopyRow label={`${SERVICE_NAME[s.service]} name`} value={s.name} onCopy={ask(s.service)} />
              <p className="text-sm text-muted">Open {SERVICE_NAME[s.service]}, send to this name and check who it is before you pay.</p>
            </>
          )}
          {answer(s.service)}
        </Card>
      ))}
      {p.bank && (
        <Card className="space-y-2 p-4" data-testid="pay-bank">
          <h3 className="font-heading text-md font-semibold">Bank transfer</h3>
          <CopyRow label="IBAN" value={groupedIban(p.bank.iban)} copy={p.bank.iban} onCopy={ask("bank")} />
          <CopyRow label="Account holder" value={p.bank.holder} />
          <CopyRow label="Reference" value={p.bank.reference} />
          {p.bank.qr && !showQr && (
            <Button
              className="w-full"
              onClick={() => {
                setShowQr(true);
                ask("bank")();
              }}
            >
              Show QR code
            </Button>
          )}
          {p.bank.qr && showQr && (
            <>
              <QrCode rows={p.bank.qr} label={`Payment code for ${amount} to ${p.bank.holder}`} />
              <p className="text-center text-sm text-muted">Scan it in your bank's app. Many European banks can read it.</p>
            </>
          )}
          {answer("bank")}
        </Card>
      )}
    </div>
  );
}
