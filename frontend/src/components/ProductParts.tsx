import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";

import { useHoldLayout } from "../desktop/useIsDesktop";
import { PLACES, type Place } from "../lib/pantry";
import { clean, lineText, nameKey, NO_AMOUNT, readAmount, showAmount, TYPED_UNITS, type Amount, type TypedUnit } from "../lib/shopping";
import { parseShoppingLine } from "../lib/shoppingLine";
import type { WaitingChange } from "../lib/shoppingQueue";
import type { Shared, Typed, TypedPack } from "../pages/useShopping";
import { Button, Card, Chip, ErrorText, Field, INPUT, Segmented } from "./ui";

/** What the shopping list (093) and the pantry (094) share: typing a product, and what is on its way. */

const NAME_MAX = 100;
const NOTE_MAX = 200;
const SUGGESTED = 6;

/** The two halves of Pantry & meals. On the phone they share one tab, on the desktop each has its own place. */
export function ListSwitch({ groupId, here }: { groupId: number; here: "shopping" | "pantry" }) {
  const navigate = useNavigate();
  return (
    <Segmented
      label="Pantry and shopping"
      value={here}
      options={[
        { value: "shopping", label: "To buy" },
        { value: "pantry", label: "At home" },
      ]}
      onChange={(to) => navigate(`/g/${groupId}/${to}`, { replace: true })}
    />
  );
}

// ---- fields ----

export interface Fields {
  name: string;
  amount: string;
  unit: TypedUnit;
  note: string;
  place: Place;
  /** YYYY-MM-DD, or "" */
  best: string;
}

export const fieldsOf = (r: Amount & { name: string; note?: string; place?: Place; best_before?: string | null }): Fields => {
  const shown = showAmount(r);
  return { name: r.name, amount: shown?.text ?? "", unit: shown?.typed ?? "piece", note: r.note ?? "", place: r.place ?? "cupboard", best: r.best_before ?? "" };
};

/** Product and amount as the server takes them, or what is wrong with them. */
export function toTyped(f: Pick<Fields, "name" | "amount" | "unit" | "note" | "best">): (Typed & { best_before: string | null }) | string {
  const name = clean(f.name);
  if (!nameKey(name)) return "Enter a product.";
  const amount = f.amount.trim() === "" ? NO_AMOUNT : readAmount(f.amount, f.unit);
  if (amount === null) return "Enter an amount such as 2 or 1.5, or leave it empty.";
  if (f.best !== "" && !/^[12]\d{3}-/.test(f.best)) return "Enter a date with a year such as 2027, or leave it empty.";
  return { name, ...amount, note: clean(f.note), best_before: f.best || null };
}

export function ProductFields({ value, onChange }: { value: Fields; onChange: (patch: Partial<Fields>) => void }) {
  return (
    <>
      <Field label="Product" value={value.name} maxLength={NAME_MAX} onChange={(e) => onChange({ name: e.target.value })} />
      <div className="grid grid-cols-2 gap-3">
        <Field label="Amount" inputMode="decimal" value={value.amount} onChange={(e) => onChange({ amount: e.target.value })} />
        <label className="flex flex-col gap-1.5">
          <span className="text-sm text-muted">Unit</span>
          <select className={`${INPUT} h-[50px]`} value={value.unit} onChange={(e) => onChange({ unit: e.target.value as TypedUnit })}>
            {Object.entries(TYPED_UNITS).map(([unit, { label }]) => (
              <option key={unit} value={unit}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>
    </>
  );
}

export const NoteField = ({ value, onChange }: { value: Fields; onChange: (patch: Partial<Fields>) => void }) => (
  <Field label="Note" value={value.note} maxLength={NOTE_MAX} onChange={(e) => onChange({ note: e.target.value })} />
);

export function HomeFields({ value, onChange }: { value: Fields; onChange: (patch: Partial<Fields>) => void }) {
  return (
    <div className="space-y-3">
      <div className="space-y-1.5">
        <span className="text-sm text-muted">Place</span>
        <Segmented label="Place" value={value.place} options={PLACES.map(([place, label]) => ({ value: place, label }))} onChange={(place) => onChange({ place })} />
      </div>
      <label className="flex flex-col gap-1.5">
        <span className="text-sm text-muted">Best before (optional)</span>
        <input type="date" className={`${INPUT} h-[50px]`} value={value.best} onChange={(e) => onChange({ best: e.target.value })} />
      </label>
    </div>
  );
}

// ---- typing ----

interface AddProps {
  s: Shared;
  /** What the field asks for, and an example. */
  label: string;
  placeholder: string;
  /** With place and date: for the pantry. */
  home?: boolean;
  /** Products that are there already, and the word for it. */
  there: { names: string[]; text: string };
  onAdd: (t: Typed & TypedPack) => Promise<boolean>;
}

export function AddProduct({ s, label, placeholder, home = false, there, onAdd }: AddProps) {
  const [text, setText] = useState("");
  // What was changed in the fields by hand wins over the line, also when the line is typed on (069).
  const [hand, setHand] = useState<Partial<Fields>>({});
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const hint = useId();
  const typing = text.trim() !== "";
  useHoldLayout(typing);
  const read = parseShoppingLine(text);
  const name = hand.name ?? read.name.slice(0, NAME_MAX);
  const fields: Fields = { name, amount: read.amount, unit: read.unit, note: "", place: s.aboutOf(name).place, best: "", ...hand };
  const typed = toTyped(fields);
  const key = nameKey(fields.name);
  const listed = new Set(there.names.map(nameKey));
  const found = typing && key ? s.suggestions.filter((x) => nameKey(x.name).includes(key) && nameKey(x.name) !== key).slice(0, SUGGESTED) : [];
  const blocked = (product: string) => home && s.marked(product)?.food === false;

  const add = async (t: typeof typed) => {
    if (typeof t === "string" || busy || blocked(t.name)) return;
    setBusy(true);
    // The text goes only when the product is safe on this device (087).
    if (await onAdd({ ...t, place: hand.place })) {
      setText("");
      setHand({});
    }
    setBusy(false);
    input.current?.focus();
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void add(typed);
  };
  const patch = (p: Partial<Fields>) => setHand((now) => ({ ...now, ...p }));
  return (
    <form onSubmit={submit} className="space-y-3">
      <div className="flex gap-2">
        <input
          ref={input}
          className={`${INPUT} min-h-14`}
          aria-label={label}
          aria-describedby={hint}
          placeholder={placeholder}
          autoComplete="off"
          enterKeyHint="done"
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <Button type="submit" variant="primary" className="shrink-0" disabled={!typing || busy || typeof typed === "string" || blocked(fields.name)}>
          Add
        </Button>
      </div>
      <span id={hint} className="sr-only">
        An amount at the beginning or the end is read, for example milk 2 l.
      </span>
      {s.error && <ErrorText>{s.error}</ErrorText>}
      {typing && (
        <Card className="space-y-3" data-testid="shopping-read">
          {found.length > 0 && (
            <div role="group" aria-label="Bought before" className="flex flex-wrap gap-2">
              {found.map((x) => (
                <Chip
                  key={x.name}
                  disabled={busy || blocked(x.name)}
                  onClick={() => void add(typeof typed === "string" ? { name: x.name, ...NO_AMOUNT, note: "", best_before: null } : { ...typed, name: x.name })}
                >
                  {x.name}
                  {listed.has(nameKey(x.name)) && <span className="text-muted"> · {there.text}</span>}
                </Chip>
              ))}
            </div>
          )}
          <ProductFields value={fields} onChange={patch} />
          {home ? <HomeFields value={fields} onChange={patch} /> : <NoteField value={fields} onChange={patch} />}
          {blocked(fields.name) && (
            <div className="flex flex-wrap items-center gap-2" data-testid="not-food">
              <p className="min-w-0 break-words text-sm">{fields.name} is marked as not food.</p>
              <Button onClick={() => void s.mark(clean(fields.name), { food: true })}>It is food</Button>
            </div>
          )}
          {typeof typed === "string" && <ErrorText>{typed}</ErrorText>}
        </Card>
      )}
    </form>
  );
}

// ---- what is on its way ----

export function Status({ s }: { s: Shared }) {
  // A change is under way for a moment after every tap; said only when it takes longer.
  const [slow, setSlow] = useState(false);
  const waits = s.waiting > 0;
  useEffect(() => {
    if (!waits) return setSlow(false);
    const timer = setTimeout(() => setSlow(true), 2_000);
    return () => clearTimeout(timer);
  }, [waits]);
  if (!waits || (s.online && !s.trouble && !slow)) return null;
  const n = s.waiting;
  return (
    <p role="status" className="break-words rounded-md bg-sunken px-4 py-3 text-sm" data-testid="shopping-waits">
      {n === 1 ? "1 change waits" : `${n} changes wait`} to be sent.
      {s.trouble ? ` ${s.trouble}` : !s.online && s.keeps ? " You can close the app; they stay on this device." : ""}
      {!s.keeps && " This browser keeps nothing: leave this page open until they are sent."}
    </p>
  );
}

const WHY: Record<string, string> = {
  list_full: "The list is full.",
  pantry_full: "The pantry is full.",
  invalid_amount: "The server did not accept the amount.",
  invalid_name: "The server did not accept the name.",
  invalid_note: "The server did not accept the note.",
  invalid_place: "The server did not accept the place.",
  not_food: "It is marked as not food.",
};
const NOT_DONE = { add: "Not added", edit: "Not changed", put: "Not added to the pantry", pantry_edit: "Not changed in the pantry" } as const;

export function NotTaken({ s }: { s: Shared }) {
  return s.open.map((r) => <OneNotTaken key={r.id} r={r} s={s} />);
}

function OneNotTaken({ r, s }: { r: WaitingChange; s: Shared }) {
  const c = r.change;
  const why = WHY[r.reason ?? ""] ?? r.reason ?? "";
  let text: string;
  let again: ReactNode = <Button onClick={() => s.retry(r)}>Try again</Button>;
  if (c.type === "finish") text = `The shopping was not finished. ${why}`;
  else if (c.type === "add" || c.type === "edit" || c.type === "put" || c.type === "pantry_edit") {
    const what = lineText({ name: c.name, amount_milli: c.amount_milli ?? null, unit: c.unit ?? "" });
    text = `${NOT_DONE[c.type]}: ${what}. ${why}`;
    if (r.state === "gone") {
      text = `“${what}” was not saved: the product was ${c.type === "edit" ? "bought" : "used up"} or removed meanwhile.`;
      again = <Button onClick={() => void s.addInstead(r)}>Add it</Button>;
    } else if (r.reason === "not_food") {
      again = <Button onClick={() => void s.foodAfterAll(r)}>It is food</Button>;
    }
  } else return null;
  return (
    <div role="alert" className="space-y-2 rounded-card border border-danger bg-card p-4" data-testid="shopping-not-taken">
      <p className="break-words text-sm">{text}</p>
      <div className="flex flex-wrap gap-2">
        {again}
        <Button variant="ghost" onClick={() => s.drop(r)}>
          {r.state === "gone" ? "OK" : "Remove"}
        </Button>
      </div>
    </div>
  );
}
