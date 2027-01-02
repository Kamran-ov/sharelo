import { useState } from "react";
import { useNavigate } from "react-router-dom";

import type { GroupDetail } from "../api";
import { useIsDesktop } from "../desktop/useIsDesktop";
import { groceryCategory, useCategories } from "../lib/categories";
import { newId } from "../lib/newId";
import { PLACES, type Arrival, type Place } from "../lib/pantry";
import { amountText, nameKey, uids, type Line } from "../lib/shopping";
import type { Shopping } from "../pages/useShopping";
import Icon from "./Icon";
import { fieldsOf, HomeFields, ProductFields, toTyped, type Fields } from "./ProductParts";
import { ReadNewReceipt } from "./ReadReceipt";
import { Button, ErrorText, List } from "./ui";
import { Frame } from "./Waiting";

/** The end of a shopping (093), and what of it goes into the pantry (094). Who corrects nothing needs one tap. */

const products = (n: number) => (n === 1 ? "1 product" : `${n} products`);

interface Row {
  line: Line;
  /** The id of the new pack: one per opening of the sheet, so a second tap cannot make a second pack. */
  item: string;
  /** Left out this time only; "not food" is remembered. */
  into: boolean;
  fields: Fields;
  /** Only a place that somebody chose is sent, and remembered by the server. */
  place?: Place;
}

export default function FinishShopping({ group, s, done: now, left, onClose }: { group: GroupDetail; s: Shopping; done: Line[]; left: number; onClose: () => void }) {
  const navigate = useNavigate();
  const desktop = useIsDesktop();
  const tree = useCategories(group.id);
  const [busy, setBusy] = useState(false);
  // What the sheet says is what it finishes, also when the other person ticks something meanwhile.
  const [done] = useState(now);
  const [rows, setRows] = useState<Row[]>(() => done.map((line) => ({ line, item: newId(), into: true, fields: fieldsOf({ ...line, place: s.aboutOf(line.name).place }) })));
  const [open, setOpen] = useState<string | null>(null);
  // Said in this sheet: shown at once, also when this phone has not seen the pantry yet.
  const [said, setSaid] = useState<Record<string, boolean>>({});

  const isFood = (r: Row) => said[nameKey(r.fields.name)] ?? s.aboutOf(r.fields.name).food;
  const food = rows.filter(isFood);
  const other = rows.filter((r) => !isFood(r));
  const wrong = food.filter((r) => r.into && typeof toTyped(r.fields) === "string");
  const patch = (item: string, p: Partial<Row>) => setRows((all) => all.map((r) => (r.item === item ? { ...r, ...p } : r)));
  const say = async (r: Row, isIt: boolean) => {
    if (!(await s.mark(r.fields.name, { food: isIt }))) return;
    setSaid((all) => ({ ...all, [nameKey(r.fields.name)]: isIt }));
    setOpen(null);
  };

  const finish = async (then?: () => void) => {
    setBusy(true);
    const put = food.flatMap((r): Arrival[] => {
      const typed = toTyped(r.fields);
      if (!r.into || typeof typed === "string") return [];
      const { name, amount_milli, unit, best_before } = typed;
      return [{ item: r.item, items: uids(r.line), name, amount_milli, unit, best_before, ...(r.place && { place: r.place }) }];
    });
    if (!(await s.finish(done, put))) return setBusy(false);
    onClose();
    then?.();
  };
  const category = tree.data ? groceryCategory(tree.data) : undefined;
  const stop = busy || wrong.length > 0;
  return (
    <Frame title="Finish shopping" onClose={onClose}>
      <div className="space-y-4">
        <p className="break-words" data-testid="finish-text">
          {products(done.length)} done.{left > 0 && ` ${products(left)} ${left === 1 ? "stays" : "stay"} on the list.`}
        </p>
        <ReadNewReceipt group={group} desktop={desktop} done={done} onAdded={onClose} />
        {food.length > 0 && (
          <section aria-label="Into the pantry" className="space-y-1.5">
            <h3 className="px-1 text-sm font-semibold text-muted">Into the pantry</h3>
            <List>
              {food.map((r) => (
                <li key={r.item} data-testid="finish-line">
                  <ArrivingLine r={r} open={open === r.item} onOpen={() => setOpen(open === r.item ? null : r.item)} onInto={(into) => patch(r.item, { into })} />
                  {open === r.item && (
                    <div className="space-y-3 px-4 pb-4">
                      <ProductFields value={r.fields} onChange={(p) => patch(r.item, { fields: { ...r.fields, ...p } })} />
                      <HomeFields value={r.fields} onChange={(p) => patch(r.item, { fields: { ...r.fields, ...p }, place: p.place ?? r.place })} />
                      <Button className="w-full" disabled={busy} onClick={() => void say(r, false)}>
                        Not food
                      </Button>
                      <p className="text-xs text-muted">“Not food” is remembered: it never goes into the pantry.</p>
                    </div>
                  )}
                </li>
              ))}
            </List>
          </section>
        )}
        {other.length > 0 && (
          <section aria-label="Not for the pantry" className="space-y-1.5" data-testid="finish-not-food">
            <h3 className="px-1 text-sm font-semibold text-muted">Not for the pantry</h3>
            <List>
              {other.map((r) => (
                <li key={r.item} className="flex items-center gap-2 py-1 pl-4 pr-1">
                  <span className="min-w-0 flex-1 break-words text-md">{r.fields.name}</span>
                  <Button variant="ghost" className="shrink-0 text-sm" aria-label={`${r.fields.name}: it is food`} disabled={busy} onClick={() => void say(r, true)}>
                    It is food
                  </Button>
                </li>
              ))}
            </List>
          </section>
        )}
        {wrong.map((r) => (
          <ErrorText key={r.item}>
            {r.line.name}: {toTyped(r.fields) as string}
          </ErrorText>
        ))}
        {s.error && <ErrorText>{s.error}</ErrorText>}
        <Button variant="primary" className="w-full" disabled={stop || tree.isPending} onClick={() => void finish(() => navigate(`/g/${group.id}/expenses`, { state: { addExpense: true, category } }))}>
          Finish and add the expense
        </Button>
        <Button className="w-full" disabled={stop} onClick={() => void finish()}>
          Finish
        </Button>
        <Button variant="ghost" className="w-full" disabled={busy} onClick={onClose}>
          Cancel
        </Button>
      </div>
    </Frame>
  );
}

function ArrivingLine({ r, open, onOpen, onInto }: { r: Row; open: boolean; onOpen: () => void; onInto: (into: boolean) => void }) {
  const typed = toTyped(r.fields);
  const amount = typeof typed === "string" ? "" : amountText(typed);
  const place = PLACES.find(([p]) => p === r.fields.place)![1];
  return (
    <div className="flex items-stretch">
      <label className="flex min-h-14 w-14 shrink-0 cursor-pointer items-center justify-center">
        <input type="checkbox" className="size-5" aria-label={`${r.fields.name} into the pantry`} checked={r.into} onChange={(e) => onInto(e.target.checked)} />
      </label>
      <button type="button" aria-expanded={open} aria-label={`Correct ${r.fields.name}`} onClick={onOpen} className="flex min-w-0 flex-1 items-center gap-2 py-2.5 pr-4 text-left">
        <span className="min-w-0 flex-1">
          <span className={`block break-words text-md ${r.into ? "font-semibold" : "text-muted line-through"}`}>{r.fields.name}</span>
          <span className="block text-sm text-muted">{[amount, r.into ? place : "left out this time"].filter(Boolean).join(" · ")}</span>
        </span>
        <span className={`shrink-0 text-muted ${open ? "rotate-180" : ""}`}>
          <Icon name="chevronDown" />
        </span>
      </button>
    </div>
  );
}
