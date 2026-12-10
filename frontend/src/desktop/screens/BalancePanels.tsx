import type { KeyboardEvent } from "react";

import type { GroupDetail, SettlementRow, Transfer } from "../../api";
import { Button, ErrorText } from "../../components/ui";
import { useMoveToHome, useSettleForm, type SettleDefaults } from "../../pages/useSettleForm";
import SidePanel from "../ui/SidePanel";

const FIELD = "h-10 w-full min-w-0 rounded-sm border border-line bg-card px-3 text-md text-ink";
const LABEL = "flex flex-col gap-1 text-sm text-muted";

const ctrlEnter = (run: () => void) => (e: KeyboardEvent) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
    e.preventDefault();
    run();
  }
};

/** Settle up on desktop (053 §6): the phone SettleSheet's form and request (`useSettleForm`) in a side panel. */
export function SettlePanel({ group, defaults, onClose, onSaved }: { group: GroupDetail; defaults: SettleDefaults; onClose: () => void; onSaved: (row: SettlementRow) => void }) {
  const { from, setFrom, to, setTo, amount, setAmount, date, setDate, notes, setNotes, error, busy, cents, save } = useSettleForm(group, defaults, onSaved);
  const submit = () => {
    if (cents === null || busy) return;
    void save();
  };
  const members = group.members.map((m) => (
    <option key={m.id} value={m.id}>
      {m.display_name}
    </option>
  ));
  const footer = (
    <div className="space-y-3">
      {error && <ErrorText>{error}</ErrorText>}
      <div className="flex items-center justify-between gap-3">
        <span className="text-xs text-muted">Ctrl/⌘ + Enter to settle · Esc to close</span>
        <Button variant="primary" className="min-h-10" disabled={cents === null || busy} onClick={submit}>
          Settle
        </Button>
      </div>
    </div>
  );
  return (
    <SidePanel title="Settle up" onClose={onClose} footer={footer}>
      <div className="grid grid-cols-2 gap-x-4 gap-y-4" onKeyDown={ctrlEnter(submit)}>
        <label className={LABEL}>
          From
          <select className={FIELD} value={from} onChange={(e) => setFrom(Number(e.target.value))}>
            {members}
          </select>
        </label>
        <label className={LABEL}>
          To
          <select className={FIELD} value={to} onChange={(e) => setTo(Number(e.target.value))}>
            {members}
          </select>
        </label>
        <label className={LABEL}>
          Amount ({group.currency})
          <input className={`${FIELD} text-right tabular-nums`} inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
        </label>
        <label className={LABEL}>
          Date
          <input type="date" className={FIELD} value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        <label className={`${LABEL} col-span-2`}>
          Note
          <input className={FIELD} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </label>
      </div>
    </SidePanel>
  );
}

/** Move to Home on desktop: the phone MoveToHomeSheet's logic (`useMoveToHome`) in a side panel. */
export function MoveToHomePanel({ group, transfer, onClose, onDone }: { group: GroupDetail; transfer: Transfer; onClose: () => void; onDone: () => void }) {
  const { amount, setAmount, error, busy, cents, lines, confirm } = useMoveToHome(group, transfer, onDone);
  const submit = () => {
    if (cents === null || busy) return;
    void confirm();
  };
  const footer = (
    <div className="space-y-3">
      {error && <ErrorText>{error}</ErrorText>}
      <div className="flex justify-end">
        <Button variant="primary" className="min-h-10" disabled={cents === null || busy} onClick={submit}>
          Move to Home
        </Button>
      </div>
    </div>
  );
  return (
    <SidePanel title="Move to Home" onClose={onClose} footer={footer}>
      <div className="space-y-4" onKeyDown={ctrlEnter(submit)}>
        <label className={LABEL}>
          Amount ({group.currency})
          <input className={`${FIELD} text-right tabular-nums`} inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
        </label>
        <ul className="space-y-1 break-words">
          <li>{lines.trip}</li>
          <li>{lines.home}</li>
        </ul>
      </div>
    </SidePanel>
  );
}
