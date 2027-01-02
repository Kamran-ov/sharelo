import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Navigate, useNavigate, useOutletContext } from "react-router-dom";

import type { GroupDetail } from "../api";
import { useHoldLayout, useIsDesktop } from "../desktop/useIsDesktop";
import { groceryCategory, useCategories } from "../lib/categories";
import { amountText, bySection, clean, lineText, nameKey, NO_AMOUNT, readAmount, SECTIONS, showAmount, TYPED_UNITS, type Line, type Section, type TypedUnit } from "../lib/shopping";
import { parseShoppingLine } from "../lib/shoppingLine";
import type { WaitingChange } from "../lib/shoppingQueue";
import { useShopping, type Shopping, type Typed } from "../pages/useShopping";
import Icon from "./Icon";
import { LastKnown } from "./Offline";
import Toast from "./Toast";
import { Button, Card, Chip, ErrorText, Field, INPUT, List, LoadFailure, LoadingBlock } from "./ui";
import { Frame } from "./Waiting";

/** Ticket 093: the shared shopping list, the same in both layouts; on a desktop the basket stands beside the list. */

const NAME_MAX = 100;
const NOTE_MAX = 200;
const SUGGESTED = 6;

export default function ShoppingPage() {
  const group = useOutletContext<GroupDetail>();
  // Somebody switched it off, or the address was typed.
  if (!group.pantry_on) return <Navigate to={`/g/${group.id}/expenses`} replace />;
  return <ShoppingList group={group} />;
}

function ShoppingList({ group }: { group: GroupDetail }) {
  const desktop = useIsDesktop();
  const s = useShopping(group);
  const [editing, setEditing] = useState<Line | null>(null);
  const [finishing, setFinishing] = useState(false);
  const open = (s.lines ?? []).filter((l) => !l.ticked);
  const done = (s.lines ?? []).filter((l) => l.ticked);
  return (
    <section data-desktop-screen={desktop ? "shopping" : undefined} aria-label="Shopping list" className={desktop ? "space-y-5 pb-6" : "space-y-4 px-5 pb-28"}>
      <h2 className={desktop ? "font-heading text-xl font-semibold" : "sr-only"}>Shopping list</h2>
      <AddProduct s={s} lines={open} />
      <Status s={s} />
      {s.open.map((r) => (
        <NotTaken key={r.id} r={r} s={s} />
      ))}
      <LastKnown reads={[`/groups/${group.id}/shopping/`]} groupId={group.id} expenses={false} />
      {s.lines === null ? (
        s.list.isError ? (
          <LoadFailure label="the shopping list" error={s.list.error} retrying={s.list.isFetching} onRetry={() => void s.list.refetch()} />
        ) : (
          <LoadingBlock label="the shopping list" />
        )
      ) : (
        <div className={desktop && s.lines.length > 0 ? "grid grid-cols-2 items-start gap-6" : "space-y-5"}>
          <div className="space-y-4" data-testid="shopping-open">
            {open.length === 0 && <p className="py-6 text-center text-muted">{done.length > 0 ? "Everything is in the basket." : "Nothing to buy. Type a product above, for example “milk 2 l”."}</p>}
            {bySection(open).map((part) => (
              <section key={part.section} aria-label={part.label}>
                <h3 className="px-1 pb-1.5 text-sm font-semibold text-muted">{part.label}</h3>
                <List>
                  {part.lines.map((l) => (
                    <Row key={l.id} line={l} onTap={() => void s.tick(l)} onEdit={() => setEditing(l)} />
                  ))}
                </List>
              </section>
            ))}
          </div>
          {done.length > 0 && (
            <section aria-label="In the basket" className="space-y-3" data-testid="shopping-done">
              <h3 className="px-1 font-heading text-md font-semibold">In the basket · {done.length}</h3>
              <List>
                {done.map((l) => (
                  <Row key={l.id} line={l} onTap={() => void s.untick(l)} />
                ))}
              </List>
              <Button variant="primary" className="w-full" onClick={() => setFinishing(true)}>
                Finish shopping
              </Button>
            </section>
          )}
        </div>
      )}
      {editing && <EditLine line={editing} s={s} onClose={() => setEditing(null)} />}
      {finishing && <Finish group={group} s={s} done={done} left={open.length} onClose={() => setFinishing(false)} />}
      {s.notice && <Toast key={s.notice.n} message={s.notice.message} onUndo={s.notice.undo} onDone={s.clearNotice} />}
    </section>
  );
}

/** The whole row is the button: one thumb, without aiming. */
function Row({ line, onTap, onEdit }: { line: Line; onTap: () => void; onEdit?: () => void }) {
  const amount = amountText(line);
  return (
    <li className="flex items-stretch" data-testid="shopping-line">
      <button type="button" role="checkbox" aria-checked={line.ticked} aria-label={lineText(line)} onClick={onTap} className="flex min-h-14 min-w-0 flex-1 items-center gap-3 py-2.5 pl-4 pr-2 text-left">
        <span aria-hidden="true" className={`flex size-6 shrink-0 items-center justify-center rounded-sm border-2 ${line.ticked ? "border-primary bg-primary text-on-primary" : "border-muted"}`}>
          {line.ticked && <Icon name="check" size={16} strokeWidth={3} />}
        </span>
        <span className="min-w-0 flex-1">
          <span className={`block break-words text-md ${line.ticked ? "text-muted line-through" : "font-semibold"}`}>{line.name}</span>
          {line.note && <span className="block break-words text-sm text-muted">{line.note}</span>}
        </span>
        {amount && <span className={`shrink-0 text-md tabular-nums ${line.ticked ? "text-muted" : ""}`}>{amount}</span>}
      </button>
      {onEdit && (
        <button type="button" aria-label={`Change ${line.name}`} className="flex min-h-14 w-12 shrink-0 items-center justify-center text-muted" onClick={onEdit}>
          <Icon name="more" />
        </button>
      )}
    </li>
  );
}

// ---- typing ----

interface Fields {
  name: string;
  amount: string;
  unit: TypedUnit;
  note: string;
}

/** The fields as the server takes them, or what is wrong with them. */
function toTyped(f: Fields): Typed | string {
  const name = clean(f.name);
  if (!nameKey(name)) return "Enter a product.";
  const amount = f.amount.trim() === "" ? NO_AMOUNT : readAmount(f.amount, f.unit);
  return amount === null ? "Enter an amount such as 2 or 1.5, or leave it empty." : { name, ...amount, note: clean(f.note) };
}

function ProductFields({ value, onChange }: { value: Fields; onChange: (patch: Partial<Fields>) => void }) {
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
      <Field label="Note" value={value.note} maxLength={NOTE_MAX} onChange={(e) => onChange({ note: e.target.value })} />
    </>
  );
}

function AddProduct({ s, lines }: { s: Shopping; lines: Line[] }) {
  const [text, setText] = useState("");
  // What was changed in the fields by hand wins over the line, also when the line is typed on (069).
  const [hand, setHand] = useState<Partial<Fields>>({});
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const hint = useId();
  const typing = text.trim() !== "";
  useHoldLayout(typing);
  const read = parseShoppingLine(text);
  const fields: Fields = { name: read.name.slice(0, NAME_MAX), amount: read.amount, unit: read.unit, note: "", ...hand };
  const typed = toTyped(fields);
  const key = nameKey(fields.name);
  const listed = new Set(lines.map((l) => nameKey(l.name)));
  const found = typing && key ? s.suggestions.filter((x) => nameKey(x.name).includes(key) && nameKey(x.name) !== key).slice(0, SUGGESTED) : [];

  const add = async (t: Typed | string) => {
    if (typeof t === "string" || busy) return;
    setBusy(true);
    // The text goes only when the product is safe on this device (087).
    if (await s.add(t)) {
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
  return (
    <form onSubmit={submit} className="space-y-3">
      <div className="flex gap-2">
        <input
          ref={input}
          className={`${INPUT} min-h-14`}
          aria-label="Add a product"
          aria-describedby={hint}
          placeholder="Add a product: milk 2 l"
          autoComplete="off"
          enterKeyHint="done"
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <Button type="submit" variant="primary" className="shrink-0" disabled={!typing || busy || typeof typed === "string"}>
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
                <Chip key={x.name} disabled={busy} onClick={() => void add(typeof typed === "string" ? { name: x.name, ...NO_AMOUNT, note: "" } : { ...typed, name: x.name })}>
                  {x.name}
                  {listed.has(nameKey(x.name)) && <span className="text-muted"> · on the list</span>}
                </Chip>
              ))}
            </div>
          )}
          <ProductFields value={fields} onChange={(patch) => setHand((now) => ({ ...now, ...patch }))} />
          {typeof typed === "string" && <ErrorText>{typed}</ErrorText>}
        </Card>
      )}
    </form>
  );
}

function EditLine({ line, s, onClose }: { line: Line; s: Shopping; onClose: () => void }) {
  const shown = showAmount(line);
  const [fields, setFields] = useState<Fields>({ name: line.name, amount: shown?.text ?? "", unit: shown?.typed ?? "piece", note: line.note });
  const [section, setSection] = useState<Section>(line.section);
  const [busy, setBusy] = useState(false);
  const typed = toTyped(fields);
  const run = async (what: () => Promise<boolean>) => {
    setBusy(true);
    if (await what()) onClose();
    else setBusy(false);
  };
  return (
    <Frame title={`Change ${line.name}`} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (typeof typed !== "string" && !busy) void run(() => s.save(line, typed, section));
        }}
      >
        <ProductFields value={fields} onChange={(patch) => setFields((now) => ({ ...now, ...patch }))} />
        <label className="flex flex-col gap-1.5">
          <span className="text-sm text-muted">Section</span>
          <select className={INPUT} value={section} onChange={(e) => setSection(e.target.value as Section)}>
            {SECTIONS.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
          <span className="text-xs text-muted">Remembered for this product, for everybody in the group.</span>
        </label>
        {typeof typed === "string" && <ErrorText>{typed}</ErrorText>}
        {s.error && <ErrorText>{s.error}</ErrorText>}
        <Button type="submit" variant="primary" className="w-full" disabled={busy || typeof typed === "string"}>
          Save
        </Button>
        <Button variant="danger" className="w-full" disabled={busy} onClick={() => void run(() => s.remove(line))}>
          Remove from the list
        </Button>
      </form>
    </Frame>
  );
}

// ---- finish ----

const products = (n: number) => (n === 1 ? "1 product" : `${n} products`);

function Finish({ group, s, done: now, left, onClose }: { group: GroupDetail; s: Shopping; done: Line[]; left: number; onClose: () => void }) {
  const navigate = useNavigate();
  const tree = useCategories(group.id);
  const [busy, setBusy] = useState(false);
  // What the sheet says is what it finishes, also when the other person ticks something meanwhile.
  const [done] = useState(now);
  const finish = async (then?: () => void) => {
    setBusy(true);
    if (!(await s.finish(done))) return setBusy(false);
    onClose();
    then?.();
  };
  const category = tree.data ? groceryCategory(tree.data) : undefined;
  return (
    <Frame title="Finish shopping" onClose={onClose}>
      <div className="space-y-4">
        <p className="break-words" data-testid="finish-text">
          {products(done.length)} done.{left > 0 && ` ${products(left)} ${left === 1 ? "stays" : "stay"} on the list.`}
        </p>
        {s.error && <ErrorText>{s.error}</ErrorText>}
        <Button variant="primary" className="w-full" disabled={busy || tree.isPending} onClick={() => void finish(() => navigate(`/g/${group.id}/expenses`, { state: { addExpense: true, category } }))}>
          Finish and add the expense
        </Button>
        <Button className="w-full" disabled={busy} onClick={() => void finish()}>
          Finish
        </Button>
        <Button variant="ghost" className="w-full" disabled={busy} onClick={onClose}>
          Cancel
        </Button>
      </div>
    </Frame>
  );
}

// ---- what is on its way ----

function Status({ s }: { s: Shopping }) {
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
  invalid_amount: "The server did not accept the amount.",
  invalid_name: "The server did not accept the name.",
  invalid_note: "The server did not accept the note.",
};

function NotTaken({ r, s }: { r: WaitingChange; s: Shopping }) {
  if (r.change.type !== "add" && r.change.type !== "edit") return null;
  const what = lineText({ name: r.change.name, amount_milli: r.change.amount_milli ?? null, unit: r.change.unit ?? "" });
  const gone = r.state === "gone";
  return (
    <div role="alert" className="space-y-2 rounded-card border border-danger bg-card p-4" data-testid="shopping-not-taken">
      <p className="break-words text-sm">
        {gone ? `“${what}” was not saved: the product was bought or removed meanwhile.` : `Not ${r.change.type === "add" ? "added" : "changed"}: ${what}. ${WHY[r.reason ?? ""] ?? r.reason ?? ""}`}
      </p>
      <div className="flex flex-wrap gap-2">
        {gone ? <Button onClick={() => void s.addInstead(r)}>Add it</Button> : <Button onClick={() => s.retry(r)}>Try again</Button>}
        <Button variant="ghost" onClick={() => s.drop(r)}>
          {gone ? "OK" : "Remove"}
        </Button>
      </div>
    </div>
  );
}
