import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { api, type SettlementRow } from "../api";
import { useMe } from "../auth";
import { formatMoney } from "../lib/money";
import { isAnsweredAlready, said } from "../lib/pay";
import { answered, dueQuestion, isMyQuestion, putAside, questionId, useAnsweredElsewhere, usePayQuestions, type PayQuestion } from "../lib/payQuestion";
import type { SettleDefaults } from "../pages/useSettleForm";
import Icon from "./Icon";
import { useNeedsInternet } from "./Offline";
import Toast from "./Toast";
import { Button, ErrorText } from "./ui";

/**
 * The question and its answers (083). Only "Yes, record it" writes, and the server records one payment however
 * often it is sent. `onDone` gets the row, or null when nothing was recorded.
 */
export function PayAnswer({ question: q, onDone, onOther }: { question: PayQuestion; onDone: (row: SettlementRow | null) => void; onOther: (d: SettleDefaults) => void }) {
  const qc = useQueryClient();
  const offline = useNeedsInternet();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [late, setLate] = useState<string | null>(null);
  const elsewhere = useAnsweredElsewhere(q);
  useEffect(() => {
    if (elsewhere && !busy && late === null) onDone(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [elsewhere, busy, late]);

  const yes = async () => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const row = await api<SettlementRow>("POST", `/groups/${q.groupId}/pay/${q.to}/paid`, { amount_cents: q.cents, after: q.after, date: q.date });
      answered(q);
      onDone(row);
    } catch (e) {
      if (isAnsweredAlready(e)) {
        answered(q);
        setLate(said(e));
      } else setError(said(e));
    } finally {
      setBusy(false);
      void qc.invalidateQueries({ queryKey: ["balances", q.groupId] });
      void qc.invalidateQueries({ queryKey: ["settlements", q.groupId] });
    }
  };
  const no = () => {
    answered(q);
    onDone(null);
  };
  const other = () => {
    answered(q);
    onOther({ from: q.from, to: q.to, cents: q.cents });
  };

  if (late !== null)
    return (
      <div className="space-y-3" data-testid="pay-late">
        <p role="status" className="break-words font-semibold">
          {late}
        </p>
        <p className="text-sm text-muted">Nothing was recorded now.</p>
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => onDone(null)}>OK</Button>
          <Button onClick={other}>Record another</Button>
        </div>
      </div>
    );
  return (
    <div className="space-y-3" data-testid="pay-question">
      <p className="break-words font-semibold">
        Did you pay {formatMoney(q.cents)} {q.currency} to {q.name}?
      </p>
      <p className="text-sm text-muted">Sharelo can't see the payment. It is made and confirmed in your bank's app.</p>
      <div className="flex flex-wrap gap-2">
        <Button variant="primary" className="min-h-11" disabled={busy || offline !== null} onClick={() => void yes()}>
          {busy ? "Recording…" : "Yes, record it"}
        </Button>
        <Button className="min-h-11" disabled={busy} onClick={no}>
          No
        </Button>
        <Button className="min-h-11" disabled={busy} onClick={other}>
          I paid another amount
        </Button>
      </div>
      {(error ?? offline) && <ErrorText>{error ?? offline}</ErrorText>}
    </div>
  );
}

/** Asks, on whatever page is open, about a payment from before the app was closed. Once, for the whole app. */
export function PayQuestions() {
  const { data: me } = useMe();
  const navigate = useNavigate();
  const all = usePayQuestions();
  const due = dueQuestion(all, me, Date.now());
  // Kept while it is on the screen: the answer takes it out of the list before its words are read.
  const [shown, setShown] = useState<PayQuestion | null>(null);
  const [recorded, setRecorded] = useState(false);
  const closeToast = useCallback(() => setRecorded(false), []);
  if (shown === null && due !== null) setShown(due);
  if (shown !== null && me && !isMyQuestion(shown, me)) setShown(null); // signed out, or somebody else is in

  if (shown === null) return recorded ? <Toast message="Payment recorded" onDone={closeToast} /> : null;
  const close = () => {
    putAside(shown);
    setShown(null);
  };
  return (
    <section
      aria-label="Open payment"
      className="fixed bottom-20 left-1/2 z-30 w-[calc(100%-2rem)] max-w-[448px] -translate-x-1/2 rounded-card border border-line bg-card p-4 text-ink shadow-fab"
    >
      <div className="flex items-start justify-between gap-2">
        <p className="min-w-0 break-words pb-2 text-sm text-muted">{shown.groupName}</p>
        <button type="button" aria-label="Ask me later" className="-mr-2 -mt-2 flex size-11 shrink-0 items-center justify-center text-muted" onClick={close}>
          <Icon name="close" size={18} />
        </button>
      </div>
      <PayAnswer
        key={questionId(shown)}
        question={shown}
        onDone={(row) => {
          setShown(null);
          setRecorded(row !== null);
        }}
        onOther={(settle) => {
          setShown(null);
          navigate(`/g/${shown.groupId}/balances`, { state: { settle } });
        }}
      />
    </section>
  );
}
