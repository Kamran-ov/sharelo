import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { api, ApiError, type GroupDetail, type SettlementRow, type Transfer } from "../api";
import { useNeedsInternet } from "../components/Offline";
import { moveToHomeLines } from "../lib/balances";
import { localToday } from "../lib/dates";
import { centsToInput, parseAmount, parseAmountForSubmit } from "../lib/money";

// Ticket 053: the settle and Move-to-Home forms' state and requests, shared by the phone sheets
// and the desktop balances panel, so both send the same body for the same input.

export interface SettleDefaults {
  from: number;
  to: number;
  cents: number;
}

/** 083: "I paid another amount", asked on any page, opens the Settle form of that group's Balances. */
export function useSettleFromElsewhere(open: (d: SettleDefaults) => void) {
  const location = useLocation();
  const navigate = useNavigate();
  const settle = (location.state as { settle?: SettleDefaults } | null)?.settle;
  useEffect(() => {
    if (!settle) return;
    open(settle);
    navigate(location.pathname, { replace: true, state: null }); // once: not again after a reload
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settle]);
}

const errorText = (e: unknown) => (e instanceof ApiError ? e.detail || e.code : "Something went wrong");

export function useSettleForm(group: GroupDetail, defaults: SettleDefaults, onSaved: (row: SettlementRow) => void) {
  const qc = useQueryClient();
  const [from, setFrom] = useState(defaults.from);
  const [to, setTo] = useState(defaults.to);
  const [amount, setAmount] = useState(centsToInput(defaults.cents));
  const [date, setDate] = useState(localToday());
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const cents = parseAmountForSubmit(amount);

  const save = async () => {
    if (cents === null) return;
    setBusy(true);
    setError(null);
    try {
      const row = await api<SettlementRow>("POST", `/groups/${group.id}/settlements/`, { from_member: from, to_member: to, amount_cents: cents, date, notes });
      await Promise.all([qc.invalidateQueries({ queryKey: ["balances", group.id] }), qc.invalidateQueries({ queryKey: ["settlements", group.id] })]);
      onSaved(row);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const blocked = useNeedsInternet();
  return { from, setFrom, to, setTo, amount, setAmount, date, setDate, notes, setNotes, error: error ?? blocked, busy: busy || blocked !== null, cents, save };
}

export function useMoveToHome(group: GroupDetail, transfer: Transfer, onDone: () => void) {
  const qc = useQueryClient();
  const [amount, setAmount] = useState(centsToInput(transfer.amount_cents));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const cents = parseAmount(amount);
  const name = (id: number) => group.members.find((m) => m.id === id)?.display_name ?? "?";
  const lines = moveToHomeLines(group.name, name(transfer.from_member), name(transfer.to_member), cents ?? transfer.amount_cents);

  const confirm = async () => {
    if (cents === null || transfer.to_profile === null) return;
    setBusy(true);
    setError(null);
    try {
      await api("POST", `/groups/${group.id}/move-to-home`, { to_profile: transfer.to_profile, amount_cents: cents, date: localToday() });
      // Home's balances live under another group id: drop every cached group's numbers.
      await Promise.all([qc.invalidateQueries({ queryKey: ["balances"] }), qc.invalidateQueries({ queryKey: ["settlements"] })]);
      onDone();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const blocked = useNeedsInternet();
  return { amount, setAmount, error: error ?? blocked, busy: busy || blocked !== null, cents, lines, confirm };
}
