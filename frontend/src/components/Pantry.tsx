import { useEffect, useState } from "react";
import { Navigate, useNavigate, useOutletContext } from "react-router-dom";

import type { GroupDetail } from "../api";
import { useIsDesktop } from "../desktop/useIsDesktop";
import { shortDay } from "../lib/dates";
import { howMuch, isSoon, PLACES, stillThere, useBy, useByText, type PackLine, type UseBy } from "../lib/pantry";
import { answeredStillThere, asksStillThere, mayAskStillThere, switchStillThere } from "../lib/stillThere";
import { useHasMeals } from "../pages/useMeals";
import { usePantry, type PantryPage as Page } from "../pages/useShopping";
import { LastKnown } from "./Offline";
import { AddProduct, fieldsOf, HomeFields, ListSwitch, NotTaken, ProductFields, Status, toTyped, type Fields } from "./ProductParts";
import { ReadNewReceipt } from "./ReadReceipt";
import Toast from "./Toast";
import { Button, Card, ErrorText, List, LoadFailure, LoadingBlock } from "./ui";
import { Frame } from "./Waiting";

/** Ticket 094: what we have at home, the same in both layouts. */

/** Nothing on this page may say whether something can still be eaten (`pantry.test.tsx` reads its words). */
const ESTIMATE = "An estimate is a typical time for this kind of product. It says nothing about the one in your kitchen.";

export default function PantryPage() {
  const group = useOutletContext<GroupDetail>();
  if (!group.pantry_on) return <Navigate to={`/g/${group.id}/expenses`} replace />;
  return <Pantry group={group} />;
}

function Pantry({ group }: { group: GroupDetail }) {
  const desktop = useIsDesktop();
  const s = usePantry(group);
  const navigate = useNavigate();
  const hasMeals = useHasMeals(group);
  const [editing, setEditing] = useState<PackLine | null>(null);
  const [products, setProducts] = useState(false);
  const lines = (s.lines ?? []).map((line) => ({ line, by: useBy(line, s.typical) }));
  const soon = lines.filter(({ by }) => isSoon(by, s.today)).sort((a, b) => (a.by!.date < b.by!.date ? -1 : a.by!.date > b.by!.date ? 1 : 0));
  const later = lines.filter((l) => !soon.includes(l));
  const places = PLACES.map(([place, label]) => ({ place, label, rows: later.filter(({ line }) => line.place === place) })).filter((p) => p.rows.length > 0);
  const row = ({ line, by }: { line: PackLine; by: UseBy | null }) => <Row key={line.id} line={line} by={by} s={s} onEdit={() => setEditing(line)} />;
  return (
    <section data-desktop-screen={desktop ? "pantry" : undefined} aria-label="Pantry" className={desktop ? "space-y-5 pb-6" : "space-y-4 px-5 pb-28"}>
      <h2 className={desktop ? "font-heading text-xl font-semibold" : "sr-only"}>Pantry</h2>
      {!desktop && <ListSwitch groupId={group.id} here="pantry" />}
      <AddProduct
        s={s}
        label="Add to the pantry"
        placeholder="What you have: rice 1 kg"
        home
        there={{ names: (s.lines ?? []).map((l) => l.name), text: "at home" }}
        onAdd={({ name, amount_milli, unit, place, best_before }) => s.put({ name, amount_milli, unit, place, best_before })}
      />
      {hasMeals && (
        <Button variant="primary" className={desktop ? "" : "w-full"} onClick={() => navigate(`/g/${group.id}/meals`)}>
          What can we cook?
        </Button>
      )}
      <ReadNewReceipt group={group} desktop={desktop} />
      <Status s={s} />
      <NotTaken s={s} />
      <LastKnown reads={[`/groups/${group.id}/pantry/`]} groupId={group.id} expenses={false} />
      {s.lines === null ? (
        s.pantry.isError ? (
          <LoadFailure label="the pantry" error={s.pantry.error} retrying={s.pantry.isFetching} onRetry={() => void s.pantry.refetch()} />
        ) : (
          <LoadingBlock label="the pantry" />
        )
      ) : (
        <div className="space-y-5" data-testid="pantry">
          <StillThere groupId={group.id} lines={s.lines} s={s} />
          {lines.length === 0 && <p className="py-6 text-center text-muted">Nothing here yet. Finish a shopping, or type what you have.</p>}
          {soon.length > 0 && (
            <section aria-label="Use soon" className="space-y-1.5" data-testid="use-soon">
              <h3 className="px-1 font-heading text-md font-semibold">Use soon</h3>
              {soon.some(({ by }) => by?.estimate) && <p className="px-1 text-sm text-muted">{ESTIMATE}</p>}
              <List className="border-highlight">{soon.map(row)}</List>
            </section>
          )}
          <div className={desktop ? "grid grid-cols-3 items-start gap-6" : "space-y-5"}>
            {places.map(({ place, label, rows }) => (
              <section key={place} aria-label={label}>
                <h3 className="px-1 pb-1.5 text-sm font-semibold text-muted">{label}</h3>
                <List>{rows.map(row)}</List>
              </section>
            ))}
          </div>
          {!soon.some(({ by }) => by?.estimate) && later.some(({ by }) => by?.estimate) && <p className="px-1 text-sm text-muted">{ESTIMATE}</p>}
          <Button variant="ghost" className="text-sm" onClick={() => setProducts(true)}>
            Remembered products
          </Button>
        </div>
      )}
      {editing && <EditPack line={editing} s={s} onClose={() => setEditing(null)} />}
      {products && <Products groupId={group.id} s={s} onClose={() => setProducts(false)} />}
      {s.notice && <Toast key={s.notice.n} message={s.notice.message} onUndo={s.notice.undo} action={s.notice.action} onDone={s.clearNotice} />}
    </section>
  );
}

const QUICK = "min-h-11 min-w-0 flex-1 rounded-md border border-line bg-card px-1 text-sm font-medium";

function Row({ line, by, s, onEdit }: { line: PackLine; by: UseBy | null; s: Page; onEdit: () => void }) {
  const amount = howMuch(line);
  const about = [line.opened_on && `opened ${shortDay(line.opened_on)}`, by && useByText(by, s.today)].filter(Boolean).join(" · ");
  const quick = (label: string, run: () => unknown) => (
    <button type="button" className={QUICK} aria-label={`${line.name}: ${label.toLowerCase()}`} onClick={() => void run()}>
      {label}
    </button>
  );
  return (
    <li className="space-y-1 px-4 pb-3 pt-1" data-testid="pantry-line">
      <button type="button" aria-label={`Change ${[line.name, amount].filter(Boolean).join(", ")}`} onClick={onEdit} className="flex min-h-11 w-full items-center gap-3 text-left">
        <span className="min-w-0 flex-1">
          <span className="block break-words text-md font-semibold">{line.name}</span>
          {about && <span className="block break-words text-sm text-muted">{about}</span>}
        </span>
        {amount && <span className="shrink-0 text-md tabular-nums">{amount}</span>}
      </button>
      <div className="flex gap-2">
        {quick("Used up", () => s.usedUp(line))}
        {line.amount_milli !== null ? quick("Half left", () => s.halve(line)) : !line.little && quick("Little left", () => s.halve(line))}
        {!line.opened_on && quick("Opened", () => s.opened(line))}
      </div>
    </li>
  );
}

/** At most five packs that nobody touched for long. Chosen once: an answer does not bring the next one. */
function StillThere({ groupId, lines, s }: { groupId: number; lines: PackLine[]; s: Page }) {
  const [asked] = useState(() => (mayAskStillThere(groupId, s.today) ? stillThere(lines, s.today).map((l) => l.id) : []));
  const [answered, setAnswered] = useState<string[]>([]);
  const [closed, setClosed] = useState(false);
  const left = closed ? [] : lines.filter((l) => asked.includes(l.id) && !answered.includes(l.id));
  const finished = asked.length > 0 && left.length === 0;
  useEffect(() => {
    if (finished) answeredStillThere(groupId, s.today);
  }, [finished, groupId, s.today]);
  if (left.length === 0) return null; // load-state: `lines` are loaded
  const answer = async (l: PackLine, what: (l: PackLine) => Promise<boolean>) => {
    if (await what(l)) setAnswered((all) => [...all, l.id]);
  };
  return (
    <Card variant="soft" className="space-y-2" role="region" aria-label="Still there?" data-testid="still-there">
      <h3 className="font-heading text-md font-semibold">Still there?</h3>
      <ul className="space-y-1">
        {left.map((l) => (
          <li key={l.id} className="flex flex-wrap items-center gap-2">
            <span className="min-w-0 flex-1 break-words">{[l.name, howMuch(l)].filter(Boolean).join(", ")}</span>
            <Button aria-label={`${l.name}: yes`} onClick={() => void answer(l, s.seen)}>
              Yes
            </Button>
            <Button aria-label={`${l.name}: no, used up`} onClick={() => void answer(l, s.usedUp)}>
              Used up
            </Button>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap gap-2">
        <Button variant="ghost" className="px-0 text-sm" onClick={() => setClosed(true)}>
          Not now
        </Button>
        <Button
          variant="ghost"
          className="text-sm"
          onClick={() => {
            switchStillThere(groupId, false);
            setClosed(true);
          }}
        >
          Don&apos;t ask again
        </Button>
      </div>
    </Card>
  );
}

function Tick({ label, hint, checked, onChange }: { label: string; hint?: string; checked: boolean; onChange: (on: boolean) => void }) {
  return (
    <div>
      <label className="flex min-h-11 items-center gap-3">
        <input type="checkbox" className="size-5" checked={checked} onChange={(e) => onChange(e.target.checked)} />
        <span>{label}</span>
      </label>
      {hint && <p className="text-xs text-muted">{hint}</p>}
    </div>
  );
}

function EditPack({ line, s, onClose }: { line: PackLine; s: Page; onClose: () => void }) {
  const [fields, setFields] = useState<Fields>(() => fieldsOf(line));
  const [little, setLittle] = useState(line.little);
  const [always, setAlways] = useState(s.marked(line.name)?.always_have ?? false);
  const [busy, setBusy] = useState(false);
  const typed = toTyped(fields);
  const patch = (p: Partial<Fields>) => setFields((now) => ({ ...now, ...p }));
  const run = async (what: () => Promise<boolean>) => {
    setBusy(true);
    if (await what()) onClose();
    else setBusy(false);
  };
  const plain = fields.amount.trim() === "";
  return (
    <Frame title={`Change ${line.name}`} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (typeof typed === "string" || busy) return;
          const { name, amount_milli, unit, best_before } = typed;
          void run(() => s.save(line, { name, amount_milli, unit, best_before, place: fields.place, little: plain && little, always_have: always }));
        }}
      >
        <ProductFields value={fields} onChange={patch} />
        {plain && <Tick label="Little left" checked={little} onChange={setLittle} />}
        <HomeFields value={fields} onChange={patch} />
        <Tick label="Always have it" hint="Goes on the shopping list by itself when the last one is used up. For everybody in the group." checked={always} onChange={setAlways} />
        {typeof typed === "string" && <ErrorText>{typed}</ErrorText>}
        {s.error && <ErrorText>{s.error}</ErrorText>}
        <Button type="submit" variant="primary" className="w-full" disabled={busy || typeof typed === "string"}>
          Save
        </Button>
        <Button className="w-full" disabled={busy} onClick={() => void run(() => s.notFood(line))}>
          Not food
        </Button>
        <Button variant="danger" className="w-full" disabled={busy} onClick={() => void run(() => s.remove(line))}>
          Remove from the pantry
        </Button>
      </form>
    </Frame>
  );
}

/** Marks can be taken back here, also when the product is not at home. */
function Products({ groupId, s, onClose }: { groupId: number; s: Page; onClose: () => void }) {
  const [asks, setAsks] = useState(() => asksStillThere(groupId));
  const parts = [
    { title: "Always at home", names: s.products.filter((p) => p.always_have).map((p) => p.name), none: "No product yet. Tick “Always have it” in the form of a product.", undo: { always_have: false } },
    { title: "Not food", names: s.products.filter((p) => p.food === false).map((p) => p.name), none: "No product yet. Mark one when you finish a shopping.", undo: { food: true } },
  ];
  return (
    <Frame title="Remembered products" onClose={onClose}>
      <div className="space-y-5">
        {parts.map(({ title, names, none, undo }) => (
          <section key={title} aria-label={title} className="space-y-1.5">
            <h3 className="px-1 text-sm font-semibold text-muted">{title}</h3>
            {names.length > 0 ? (
              <List>
                {names.map((name) => (
                  <li key={name} className="flex items-center gap-2 py-1 pl-4 pr-1">
                    <span className="min-w-0 flex-1 break-words">{name}</span>
                    <Button variant="ghost" className="shrink-0 text-sm" aria-label={`Remove ${name} from “${title}”`} onClick={() => void s.mark(name, undo)}>
                      Remove
                    </Button>
                  </li>
                ))}
              </List>
            ) : (
              <p className="px-1 text-sm text-muted">{none}</p>
            )}
          </section>
        ))}
        {s.error && <ErrorText>{s.error}</ErrorText>}
        <Tick
          label="Ask “Still there?”"
          hint="At most once a week, about products that nobody touched for long. Only on this device."
          checked={asks}
          onChange={(on) => {
            switchStillThere(groupId, on);
            setAsks(on);
          }}
        />
      </div>
    </Frame>
  );
}
