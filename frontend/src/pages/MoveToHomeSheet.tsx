import type { GroupDetail, Transfer } from "../api";
import Sheet from "../components/Sheet";
import { useMoveToHome } from "./useSettleForm";

export default function MoveToHomeSheet({ group, transfer, onClose, onDone }: { group: GroupDetail; transfer: Transfer; onClose: () => void; onDone: () => void }) {
  const { amount, setAmount, error, busy, cents, lines, confirm } = useMoveToHome(group, transfer, onDone);

  return (
    <Sheet title="Move to Home" onClose={onClose}>
      <div className="space-y-4">
        <label className="block">
          <span className="text-sm text-muted">Amount ({group.currency})</span>
          <input className="mt-1 block min-h-11 w-full rounded-md border border-line bg-card px-3" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
        </label>
        <ul className="space-y-1 break-words">
          <li>{lines.trip}</li>
          <li>{lines.home}</li>
        </ul>
        {error && (
          <p role="alert" className="break-words text-danger">
            {error}
          </p>
        )}
        <button type="button" disabled={cents === null || busy} onClick={confirm} className="min-h-14 w-full rounded-md bg-primary font-semibold text-on-primary disabled:opacity-50">
          Move to Home
        </button>
      </div>
    </Sheet>
  );
}
