import type { RememberConflict } from "../lib/bankImport";

/**
 * Ticket 064: rows of one import that would remember different things for one shop. The person picks
 * the answer to keep; nothing is preselected, because the last one used to win silently.
 */
export default function RememberConflicts({ conflicts, chosen, onChoose }: { conflicts: RememberConflict[]; chosen: Record<string, string>; onChoose: (shopKey: string, option: string) => void }) {
  return (
    <div data-testid="remember-conflicts" className="space-y-4">
      <p className="text-sm text-muted">Every row is imported as shown. This only decides what is suggested next time.</p>
      {conflicts.map((c) => (
        <fieldset key={c.shopKey} className="space-y-2">
          <legend className="break-words font-medium">{c.shop}</legend>
          {c.options.map((o) => (
            <label key={o.key} className="flex min-h-11 items-center gap-3 text-sm">
              <input type="radio" className="size-5" name={`remember-${c.shopKey}`} checked={chosen[c.shopKey] === o.key} onChange={() => onChoose(c.shopKey, o.key)} />
              <span className="min-w-0 break-words">
                {o.label}
                <span className="text-muted"> · {o.rows.length === 1 ? "1 row" : `${o.rows.length} rows`}</span>
              </span>
            </label>
          ))}
        </fieldset>
      ))}
    </div>
  );
}
