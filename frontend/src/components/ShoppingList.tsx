import { useState } from "react";
import { Navigate, useOutletContext } from "react-router-dom";

import type { GroupDetail } from "../api";
import { useIsDesktop } from "../desktop/useIsDesktop";
import { amountText, bySection, lineText, SECTIONS, type Line, type Section } from "../lib/shopping";
import { useShopping, type Shopping } from "../pages/useShopping";
import Finish from "./FinishShopping";
import Icon from "./Icon";
import { LastKnown } from "./Offline";
import { AddProduct, fieldsOf, ListSwitch, NoteField, NotTaken, ProductFields, Status, toTyped, type Fields } from "./ProductParts";
import Toast from "./Toast";
import { Button, ErrorText, INPUT, List, LoadFailure, LoadingBlock } from "./ui";
import { Frame } from "./Waiting";

/** Ticket 093: the shared shopping list, the same in both layouts; on a desktop the basket stands beside the list. */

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
      {!desktop && <ListSwitch groupId={group.id} here="shopping" />}
      <AddProduct
        s={s}
        label="Add a product"
        placeholder="Add a product: milk 2 l"
        there={{ names: open.map((l) => l.name), text: "on the list" }}
        onAdd={({ name, amount_milli, unit, note }) => s.add({ name, amount_milli, unit, note })}
      />
      <Status s={s} />
      <NotTaken s={s} />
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

function EditLine({ line, s, onClose }: { line: Line; s: Shopping; onClose: () => void }) {
  const [fields, setFields] = useState<Fields>(() => fieldsOf(line));
  const [section, setSection] = useState<Section>(line.section);
  const [busy, setBusy] = useState(false);
  const typed = toTyped(fields);
  const patch = (p: Partial<Fields>) => setFields((now) => ({ ...now, ...p }));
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
          if (typeof typed === "string" || busy) return;
          const { name, amount_milli, unit, note } = typed;
          void run(() => s.save(line, { name, amount_milli, unit, note }, section));
        }}
      >
        <ProductFields value={fields} onChange={patch} />
        <NoteField value={fields} onChange={patch} />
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
