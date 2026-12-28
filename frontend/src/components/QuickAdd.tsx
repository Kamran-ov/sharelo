import type { GroupDetail } from "../api";
import { shortDay } from "../lib/dates";
import type { FormValues } from "../lib/expenseBody";
import { formatMoney } from "../lib/money";
import { isChosen, whoHowButtons, whoHowSentence } from "../lib/whoHow";
import type { useExpenseForm } from "../pages/expenseForm";
import { Chip } from "./ui";

type Form = ReturnType<typeof useExpenseForm>;

// Ticket 069: the parts of the add form both layouts show, over `useExpenseForm`.

/** The one-line field, how it was read, the question when it is unclear, and earlier descriptions. */
export function QuickLineField({ form, className }: { form: Form; className: string }) {
  const { line, v, cents, chips } = form;
  const { read } = line;
  const said = [
    cents !== null ? `${formatMoney(cents)} ${v.currency}` : "No amount yet",
    v.description || "no description yet",
    read.dateWord === "yesterday" ? `yesterday, ${shortDay(v.date)}` : read.dateWord === "today" ? `today, ${shortDay(v.date)}` : null,
  ].filter(Boolean);
  return (
    <div className="space-y-2">
      <label className="block">
        <span className="text-sm text-muted">In one line</span>
        <input ref={line.ref} className={className} placeholder="12.50 mercato" autoComplete="off" autoFocus value={line.text} onChange={(e) => line.setText(e.target.value)} />
      </label>
      {line.text.trim() !== "" && read.choices.length === 0 && (
        <p className="break-words text-sm text-muted" data-testid="read-as" aria-live="polite">
          {said.join(" · ")}
        </p>
      )}
      {read.choices.length > 0 && (
        <div role="group" aria-label="Which number is it" className="space-y-2">
          <p className="text-sm font-medium" role="status">
            Which is the amount?
          </p>
          <div className="flex flex-wrap gap-2">
            {read.choices.map((c, i) => (
              <Chip key={i} onClick={() => line.choose(i)}>
                {formatMoney(c.cents)}
              </Chip>
            ))}
          </div>
        </div>
      )}
      {chips.length > 0 && (
        <div className="flex flex-wrap gap-2" role="group" aria-label="Used before">
          {chips.map((r) => (
            <Chip key={r.description} className="max-w-full break-words" onClick={() => form.set({ description: r.description })}>
              {r.description}
            </Chip>
          ))}
        </div>
      )}
    </div>
  );
}

/** Who paid and how, in one tap; the sentence always says what will be saved. */
export function WhoHowPicker({ group, v, set }: { group: GroupDetail; v: FormValues; set: Form["set"] }) {
  const buttons = whoHowButtons(group);
  if (buttons.length === 0) return null;
  return (
    <div className="space-y-2">
      <div className="grid grid-cols-2 gap-2" role="group" aria-label="Who and how">
        {buttons.map((b) => {
          const on = isChosen(b, v);
          return (
            <button
              key={b.key}
              type="button"
              aria-pressed={on}
              className={`min-h-11 min-w-0 break-words rounded-md border px-3 py-2 text-sm font-medium ${on ? "border-primary bg-primary text-on-primary" : "border-line bg-card text-ink"}`}
              onClick={() => set({ payerId: b.payerId, who: b.who, mode: "none" })}
            >
              {b.label}
            </button>
          );
        })}
      </div>
      <p className="break-words text-sm text-muted" data-testid="who-how" aria-live="polite">
        {whoHowSentence(v, group)}
      </p>
    </div>
  );
}

/** Nothing is filled in silently: which parts came from last time, and what could not. */
export function LastTimeNote({ form }: { form: Form }) {
  const from = form.fromLastTime;
  const split = !form.solo && from?.split;
  const parts = [from?.category && "Category", split && "split"].filter(Boolean).join(" and ");
  if (!parts && !form.splitLost) return null;
  return (
    <p className="break-words text-sm text-muted" data-testid="from-last-time">
      {parts && `${parts[0].toUpperCase()}${parts.slice(1)} from last time. `}
      {form.splitLost && "Last time's split can't be repeated, using the category's."}
    </p>
  );
}
