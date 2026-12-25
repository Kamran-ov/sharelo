// Ticket 063: the controls beside the period, shared by the phone and the desktop Insights.
import { personFill, type Lens, type Measure, type Person } from "../lib/people";
import { INPUT, SEG_TRACK, segItem } from "./ui";

/** A person's colour mark; their name is always written beside it. */
export function PersonDot({ slot }: { slot: number }) {
  return <span aria-hidden="true" className={`inline-block size-2.5 shrink-0 rounded-[3px] ${personFill(slot)}`} />;
}

// The person group takes a whole phone row (260 px and Spent | Paid do not fit beside each
// other there), so a name is not broken in the middle.
/** Up to three people as buttons, more as a list. */
const MAX_BUTTONS = 3;

export function PersonFilter({ people, lens, onPerson, onMeasure }: { people: Person[]; lens: Lens; onPerson: (id: number | null) => void; /** Left out: the page is always Spent (065). */ onMeasure?: (m: Measure) => void }) {
  if (people.length < 2) return null;
  const who = lens.person?.id ?? null;
  return (
    <div className="flex flex-wrap items-center gap-2" data-testid="person-filter">
      {people.length <= MAX_BUTTONS ? (
        <div role="group" aria-label="Person" className={`${SEG_TRACK} min-w-[260px] flex-1`}>
          <button type="button" aria-pressed={who === null} className={segItem(who === null)} onClick={() => onPerson(null)}>
            Everyone
          </button>
          {people.map((p) => (
            <button key={p.id} type="button" aria-pressed={who === p.id} className={segItem(who === p.id)} onClick={() => onPerson(p.id)}>
              <PersonDot slot={p.slot} /> {p.label}
            </button>
          ))}
        </div>
      ) : (
        <label className="flex min-w-[200px] flex-1 items-center gap-2 text-sm text-muted">
          {lens.person && <PersonDot slot={lens.person.slot} />}
          <select aria-label="Person" className={INPUT} value={who ?? ""} onChange={(e) => onPerson(e.target.value ? Number(e.target.value) : null)}>
            <option value="">Everyone</option>
            {people.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
        </label>
      )}
      {onMeasure && (
        <div role="group" aria-label="Spent or paid" className={`${SEG_TRACK} w-[132px] shrink-0`}>
          {(["spent", "paid"] as const).map((m) => (
            <button key={m} type="button" aria-pressed={lens.measure === m} className={segItem(lens.measure === m)} onClick={() => onMeasure(m)}>
              {m === "spent" ? "Spent" : "Paid"}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export function InsightsTabs({ compare, onChange }: { compare: boolean; onChange: (compare: boolean) => void }) {
  return (
    <div role="group" aria-label="Insights view" className={SEG_TRACK}>
      <button type="button" aria-pressed={!compare} className={segItem(!compare)} onClick={() => onChange(false)}>
        Overview
      </button>
      <button type="button" aria-pressed={compare} className={segItem(compare)} onClick={() => onChange(true)}>
        Compare people
      </button>
    </div>
  );
}

/** The link named someone who is not counted here: said, never silent. */
export function UnknownPerson() {
  return (
    <p role="status" className="rounded-card border border-line bg-highlight-soft px-4 py-2.5 text-sm" data-testid="unknown-person">
      The person in this link is not counted here, so it shows everyone.
    </p>
  );
}

/** Replaces "Who spent on what" (051): one place answers it. */
export function CompareLink({ onOpen }: { onOpen: () => void }) {
  return (
    <section aria-label="Who spent on what" className="flex items-center justify-between gap-3 rounded-card border border-line bg-card px-4 py-2">
      <span className="text-sm text-muted">Who spent on what?</span>
      <button type="button" className="min-h-11 font-semibold text-primary" onClick={onOpen}>
        Compare people
      </button>
    </section>
  );
}
