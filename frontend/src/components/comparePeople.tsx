// The Compare people cards (063), one set for both layouts: plain HTML/CSS like every Insights
// chart. A person's mark has their own colour (`--person-N`, by slot), a name always beside it or
// in the legend above, and no colour or word says who did "better". Every amount is a link to the
// expenses it adds up.
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { barWidth, compactMoney, percentOf } from "../lib/insights";
import { formatMoney } from "../lib/money";
import { differenceText, KIND_LABELS, personFill, type Kind, type Person } from "../lib/people";
import type { PeopleCategory, PeopleCompare, PeopleReport, TimeGroup } from "../pages/usePeopleReport";
import { ChartCard } from "./charts";
import { PersonDot } from "./PersonFilter";
import { INPUT, SEG_TRACK, segItem } from "./ui";
import { useTip } from "./useTip";

const LINK = "tabular-nums text-ink underline-offset-2 hover:underline";

function Money({ cents, to, label, className = "" }: { cents: number; to: string; label: string; className?: string }) {
  if (cents === 0) return <span className={`tabular-nums text-muted ${className}`}>{formatMoney(0)}</span>;
  return (
    <Link to={to} aria-label={`${label}: ${formatMoney(cents)}, show expenses`} className={`${LINK} ${className}`}>
      {formatMoney(cents)}
    </Link>
  );
}

export function KindSwitch({ value, onChange }: { value: Kind; onChange: (k: Kind) => void }) {
  return (
    <div role="group" aria-label="Which spending" className={SEG_TRACK}>
      {(["all", "personal", "shared"] as const).map((k) => (
        <button key={k} type="button" aria-pressed={value === k} className={segItem(value === k)} onClick={() => onChange(k)}>
          {KIND_LABELS[k]}
        </button>
      ))}
    </div>
  );
}

export function PeopleLegend({ people }: { people: Person[] }) {
  return (
    <ul aria-label="People" className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
      {people.map((p) => (
        <li key={p.id} className="flex items-center gap-1.5">
          <PersonDot slot={p.slot} />
          {p.label}
        </li>
      ))}
    </ul>
  );
}

/** One card per person: Spent, of which Shared and Personal, Paid, and their part of the total. */
export function PersonCards({ report, compare, className = "" }: { report: PeopleReport; compare: PeopleCompare; className?: string }) {
  const { kind, link } = compare;
  return (
    <ul className={`grid gap-3 ${className}`} aria-label="Per person">
      {report.people.map((p) => (
        <li key={p.person} className="min-w-0 rounded-card border border-line bg-card p-4" data-testid="person-card" data-person={p.label}>
          <p className="flex items-center gap-1.5 text-sm font-medium">
            <PersonDot slot={p.color_slot} />
            <span className="min-w-0 break-words">{p.label}</span>
          </p>
          <p className="mt-1 font-heading text-xl font-semibold">
            <Money cents={p.spent_cents} to={link(p.person)} label={`${p.label} spent`} />
          </p>
          <p className="text-xs text-muted">
            {kind === "all" ? "Spent" : KIND_LABELS[kind]} · {percentOf(p.spent_cents, report.total_cents) || "0%"} of the total
          </p>
          <dl className="mt-2 space-y-0.5 text-sm">
            <Part name="Shared" on={kind !== "personal"}>
              <Money cents={p.shared_cents} to={link(p.person, { kind: "shared" })} label={`${p.label} shared`} />
            </Part>
            <Part name="Personal" on={kind !== "shared"}>
              <Money cents={p.personal_cents} to={link(p.person, { kind: "personal" })} label={`${p.label} personal`} />
            </Part>
            <Part name="Paid" on>
              <Money cents={p.paid_cents} to={link(p.person, { measure: "paid" })} label={`${p.label} paid`} />
            </Part>
          </dl>
        </li>
      ))}
    </ul>
  );
}

/** The part the switch leaves out is not shown: it is not in the figure above it. */
function Part({ name, on, children }: { name: string; on: boolean; children: ReactNode }) {
  if (!on) return null;
  return (
    <div className="flex justify-between gap-2">
      <dt className="text-muted">{name}</dt>
      <dd>{children}</dd>
    </div>
  );
}

/** Columns side by side per person, one group per month (or per day of a short trip). */
export function PeopleOverTime({ report, compare, height = 140 }: { report: PeopleReport; compare: PeopleCompare; height?: number }) {
  const { bind, tip } = useTip();
  const groups = compare.overTime(report);
  const people = groups[0]?.cents.map((c) => c.person) ?? [];
  const max = Math.max(0, ...groups.flatMap((g) => g.cents.map((c) => c.cents)));
  // Never thinner than a finger can find; a long trip or a crowd scrolls sideways inside the card.
  const cols = { gridTemplateColumns: `repeat(${groups.length}, minmax(${people.length * 10 + 6}px, 1fr))` };
  const table = groups.flatMap((g) => g.cents.map((c) => ({ key: `${g.key}-${c.person.id}`, label: `${g.name} · ${c.person.label}`, cents: c.cents })));
  const mark = (g: TimeGroup, c: TimeGroup["cents"][number], i: number) => {
    const key = `${g.key}-${c.person.id}`;
    const text = `${c.person.label}, ${g.name}: ${formatMoney(c.cents)}`;
    const edge = i < groups.length / 2 ? "left-0" : "right-0";
    return (
      <div key={key} className="relative flex h-full min-w-0 flex-1 flex-col justify-end" data-testid="people-mark" data-key={g.key} data-person={c.person.label}>
        {tip(key, text, `top-0 ${edge}`)}
        {c.cents > 0 && (
          <Link to={compare.link(c.person.id, { range: g.range })} aria-label={`${text}, show expenses`} className="flex h-full flex-col justify-end hover:opacity-80" {...bind(key)}>
            <span className={`mx-auto block w-full max-w-6 rounded-t-[3px] ${personFill(c.person.slot)}`} style={{ height: barWidth(c.cents, max) }} />
          </Link>
        )}
      </div>
    );
  };
  return (
    <ChartCard title="Over time" table={table} aside={<span className="text-xs text-muted tabular-nums">{max > 0 ? `highest ${compactMoney(max)}` : ""}</span>}>
      <PeopleLegend people={people} />
      <div className="overflow-x-auto">
        <div role="group" aria-label={report.over_time.unit === "day" ? "Spent by day and person" : "Spent by month and person"} className="grid items-end gap-1.5 border-b border-line" style={{ ...cols, height }}>
          {groups.map((g, i) => (
            <div key={g.key} className="flex h-full items-end justify-center gap-0.5">
              {g.cents.map((c) => mark(g, c, i))}
            </div>
          ))}
        </div>
        <div className="mt-1 grid gap-1.5 text-center text-xs text-muted" style={cols} aria-hidden="true">
          {groups.map((g) => (
            <span key={g.key} className="truncate">
              {g.label}
            </span>
          ))}
        </div>
      </div>
    </ChartCard>
  );
}

/** Per category one bar per person on one scale, sorted by total, with the pair's difference. */
export function PeopleCategories({ report, compare, title, onOpen, aside }: { report: PeopleReport; compare: PeopleCompare; title: string; onOpen?: (key: string) => void; aside?: ReactNode }) {
  const max = Math.max(0, ...report.categories.flatMap((c) => c.people.map((p) => p.cents)));
  const table = report.categories.flatMap((c) => c.people.map((p) => ({ key: `${c.key}-${p.person}`, label: `${c.label} · ${compare.person(p.person).label}`, cents: p.cents })));
  return (
    <ChartCard title={title} table={table} aside={aside}>
      {report.categories.length === 0 && <p className="text-sm text-muted">Nothing in this selection.</p>}
      <ul className="space-y-4">
        {report.categories.map((c) => (
          <CategoryRow key={c.key} row={c} report={report} compare={compare} max={max} onOpen={onOpen} />
        ))}
      </ul>
    </ChartCard>
  );
}

function CategoryRow({ row, report, compare, max, onOpen }: { row: PeopleCategory; report: PeopleReport; compare: PeopleCompare; max: number; onOpen?: (key: string) => void }) {
  const pair = report.pair;
  return (
    <li data-testid="people-category" data-label={row.label} className="space-y-1.5">
      <div className="flex items-baseline justify-between gap-2 text-md">
        {onOpen ? (
          <button type="button" aria-label={`${row.label}: open sub-categories`} className="min-h-8 min-w-0 break-words text-left font-medium text-ink underline-offset-2 hover:underline" onClick={() => onOpen(row.key)}>
            {row.label} <span aria-hidden="true">›</span>
          </button>
        ) : (
          <span className="min-w-0 break-words font-medium">{row.label}</span>
        )}
        <b className="shrink-0 tabular-nums">{formatMoney(row.cents)}</b>
      </div>
      <ul className="space-y-1">
        {row.people.map((p) => {
          const person = compare.person(p.person);
          const bar = (
            <>
              <span className="w-20 shrink-0 truncate text-left text-muted">{person.label}</span>
              <span className="block h-2.5 min-w-0 flex-1 rounded-sm bg-line-subtle">
                <span className={`block h-2.5 rounded-r-[3px] ${personFill(person.slot)}`} style={{ width: barWidth(p.cents, max) }} />
              </span>
              <span className="w-20 shrink-0 text-right tabular-nums">{formatMoney(p.cents)}</span>
            </>
          );
          const label = `${person.label}, ${row.label}: ${formatMoney(p.cents)}`;
          return (
            <li key={p.person} data-testid="people-bar" data-person={person.label}>
              {p.cents > 0 ? (
                <Link to={compare.link(p.person, { category: row.key })} aria-label={`${label}, show expenses`} className="flex min-h-8 items-center gap-2 rounded-md text-sm text-ink hover:bg-sunken">
                  {bar}
                </Link>
              ) : (
                <span role="img" aria-label={label} className="flex min-h-8 items-center gap-2 text-sm">
                  {bar}
                </span>
              )}
            </li>
          );
        })}
      </ul>
      {pair && row.diff_cents != null && <p className="text-xs text-muted">{differenceText(compare.person(pair.a).label, compare.person(pair.b).label, row.diff_cents)}</p>}
    </li>
  );
}

/** The five categories where the two people differ most. */
export function Differences({ report, compare }: { report: PeopleReport; compare: PeopleCompare }) {
  if (!report.pair) return null;
  const [a, b] = [compare.person(report.pair.a), compare.person(report.pair.b)];
  return (
    <section aria-label="Biggest differences" className="rounded-card border border-line bg-card">
      <h2 className="px-4 pb-1.5 pt-3.5 font-heading text-md font-semibold">Biggest differences</h2>
      {report.differences.length === 0 && <p className="border-t border-line-subtle px-4 py-2.5 text-sm text-muted">The same for both in every category.</p>}
      <ul>
        {report.differences.map((d) => (
          <li key={d.key} className="border-t border-line-subtle px-4 py-2.5 text-sm" data-testid="difference-row">
            <span className="block text-md font-medium">{d.label}</span>
            <span className="text-muted">{differenceText(a.label, b.label, d.diff_cents)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** With more than two people: which two are compared. Each list leaves the other's choice out. */
export function PairPicker({ people, pair, onChange }: { people: Person[]; pair: { a: number; b: number } | null; onChange: (a: number, b: number) => void }) {
  if (people.length < 3 || !pair) return null;
  const pick = (label: string, value: number, other: number, set: (id: number) => void) => (
    <select aria-label={label} className={INPUT} value={value} onChange={(e) => set(Number(e.target.value))}>
      {people
        .filter((p) => p.id !== other)
        .map((p) => (
          <option key={p.id} value={p.id}>
            {p.label}
          </option>
        ))}
    </select>
  );
  return (
    <div className="flex items-center gap-2 text-sm text-muted" data-testid="pair-picker">
      <span className="shrink-0">Compare</span>
      {pick("First person", pair.a, pair.b, (a) => onChange(a, pair.b))}
      <span className="shrink-0">with</span>
      {pick("Second person", pair.b, pair.a, (b) => onChange(pair.a, b))}
    </div>
  );
}
