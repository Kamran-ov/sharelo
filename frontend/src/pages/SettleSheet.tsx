import type { GroupDetail, SettlementRow } from "../api";
import Sheet from "../components/Sheet";
import { useSettleForm, type SettleDefaults } from "./useSettleForm";

export type { SettleDefaults } from "./useSettleForm";

export default function SettleSheet({
  group,
  defaults,
  onClose,
  onSaved,
}: {
  group: GroupDetail;
  defaults: SettleDefaults;
  onClose: () => void;
  onSaved: (row: SettlementRow) => void;
}) {
  const { from, setFrom, to, setTo, amount, setAmount, date, setDate, notes, setNotes, error, busy, cents, save } = useSettleForm(group, defaults, onSaved);

  const members = (
    <>
      {group.members.map((m) => (
        <option key={m.id} value={m.id}>
          {m.display_name}
        </option>
      ))}
    </>
  );
  return (
    <Sheet title="Settle up" onClose={onClose}>
      <div className="space-y-4">
        <label className="block">
          <span className="text-sm text-muted">From</span>
          <select className="mt-1 block min-h-11 w-full rounded-md border border-line bg-card px-3" value={from} onChange={(e) => setFrom(Number(e.target.value))}>
            {members}
          </select>
        </label>
        <label className="block">
          <span className="text-sm text-muted">To</span>
          <select className="mt-1 block min-h-11 w-full rounded-md border border-line bg-card px-3" value={to} onChange={(e) => setTo(Number(e.target.value))}>
            {members}
          </select>
        </label>
        <label className="block">
          <span className="text-sm text-muted">Amount ({group.currency})</span>
          <input className="mt-1 block min-h-11 w-full rounded-md border border-line bg-card px-3" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
        </label>
        <label className="block">
          <span className="text-sm text-muted">Date</span>
          <input type="date" className="mt-1 block min-h-11 w-full rounded-md border border-line bg-card px-3" value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        <label className="block">
          <span className="text-sm text-muted">Note</span>
          <input className="mt-1 block min-h-11 w-full rounded-md border border-line bg-card px-3" value={notes} onChange={(e) => setNotes(e.target.value)} />
        </label>
        {error && (
          <p role="alert" className="break-words text-danger">
            {error}
          </p>
        )}
        <button type="button" disabled={cents === null || busy} onClick={save} className="min-h-14 w-full rounded-md bg-primary font-semibold text-on-primary disabled:opacity-50">
          Settle
        </button>
      </div>
    </Sheet>
  );
}
