// The manual-rate prompt of both Splitwise imports (049): one input per currency no source has.
import { missingLabel, parseRateInput, type MissingRates } from "../lib/rates";
import { Button, INPUT } from "./ui";

export function RatePrompt({
  missing,
  typed,
  onType,
  onCheck,
  busy,
}: {
  missing: MissingRates[];
  typed: Record<string, string>;
  onType: (currency: string, text: string) => void;
  onCheck: () => void;
  busy: boolean;
}) {
  const ready = missing.every((m) => parseRateInput(typed[m.currency] ?? "") !== null);
  return (
    <div className="space-y-2" data-testid="rate-prompt">
      <p className="text-sm">No exchange rate source has these days. Enter one rate for each; it is used only for the days listed.</p>
      {missing.map((m) => (
        <label key={m.currency} className="flex flex-col gap-1">
          <span className="text-sm text-muted">{missingLabel(m)}</span>
          <span className="flex items-center gap-2">
            <span className="shrink-0 text-sm">1 EUR =</span>
            <input
              className={INPUT}
              inputMode="decimal"
              autoComplete="off"
              aria-label={`Rate for ${m.currency}`}
              data-testid={`rate-input-${m.currency}`}
              value={typed[m.currency] ?? ""}
              onChange={(e) => onType(m.currency, e.target.value)}
            />
            <span className="shrink-0 text-sm">{m.currency}</span>
          </span>
        </label>
      ))}
      <Button variant="secondary" className="w-full" disabled={busy || !ready} data-testid="rate-check" onClick={onCheck}>
        Check again
      </Button>
    </div>
  );
}

/** One line under a preview: rates Home will lack for a trip currency (not blocking). */
export function HomeRatesNote({ missing }: { missing: MissingRates[] }) {
  if (missing.length === 0) return null;
  return (
    <p className="text-sm text-muted" data-testid="home-rates-note">
      Insights for this trip will need rates for {missing.map(missingLabel).join("; ")}. They are not needed to import; an admin can fill them with{" "}
      <code>fetch_rates --currency {missing[0].currency}</code>.
    </p>
  );
}
