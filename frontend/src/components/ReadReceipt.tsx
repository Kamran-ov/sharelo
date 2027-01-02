import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";

import { api, ApiError, type GroupDetail } from "../api";
import { meKey, useMe } from "../auth";
import { useHoldLayout } from "../desktop/useIsDesktop";
import { focusables } from "../desktop/ui/focus";
import { AI_CONSENT, AI_CONSENT_END, AI_CONSENT_INTRO, AI_CONSENT_VERSION } from "../lib/aiConsent";
import { shortDay } from "../lib/dates";
import { formatMoney } from "../lib/money";
import { newId } from "../lib/newId";
import { PLACES, type Place } from "../lib/pantry";
import { prepareReceipt } from "../lib/receiptImage";
import { confirmBody, notOnReceipt, sortLines, type Differs, type Group, type Reading, type ReviewLine, type Sorted } from "../lib/receiptReading";
import { amountText, nameKey, uids, type Line } from "../lib/shopping";
import { errorText } from "../pages/useExpenseActions";
import { useReceiptLists, type ReceiptLists } from "../pages/useShopping";
import Icon from "./Icon";
import { useNeedsInternet } from "./Offline";
import { fieldsOf, HomeFields, ProductFields, toTyped, type Fields } from "./ProductParts";
import { PickButton } from "./Receipts";
import { Button, Card, ErrorText, List, LoadFailure, LoadingBlock } from "./ui";

/** Ticket 095: agree, read, check, add. One full page for both layouts, above whatever it was opened from. */

/** A receipt photo of an expense, or a new photo, which is read and not kept. */
export type Source = { expenseId: number; receiptId: string } | File;

/** Null when this person cannot use it: then there is no button at all. */
export function useReading(group: GroupDetail | undefined): { agreed: boolean } | null {
  const { data: me } = useMe();
  return (group?.pantry_on && me?.ai) || null;
}

const ASK_AGAIN_MS = 3_000;
const ASK_AT_MOST = 40; // two minutes: the server then takes over a reading that broke off
/** What the same photo gives again: no "Try again". */
const FINAL = new Set(["ai_off", "ai_month_limit", "ai_day_limit", "only_photos", "receipt_too_long", "pantry_off"]);

export default function ReadReceipt({ group, source, done, onClose, onAdded }: { group: GroupDetail; source: Source; done?: Line[]; onClose: () => void; onAdded?: () => void }) {
  const reading = useReading(group);
  const [agreed, setAgreed] = useState(reading?.agreed ?? false);
  const [changed, setChanged] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const close = () => (changed && !leaving ? setLeaving(true) : onClose());
  return (
    <FullPage title="Read a receipt" onClose={close}>
      {leaving && (
        <div role="alertdialog" aria-label="Close without adding" className="space-y-3 rounded-card border border-danger bg-danger-soft p-4">
          <p>Close without adding? What you changed here is lost. The receipt can be opened again without reading it again.</p>
          <div className="flex gap-2">
            <Button className="flex-1" onClick={() => setLeaving(false)}>
              Stay
            </Button>
            <Button variant="danger" className="flex-1" onClick={onClose}>
              Close
            </Button>
          </div>
        </div>
      )}
      {agreed ? <Steps group={group} source={source} done={done} onChanged={() => setChanged(true)} onClose={onClose} onAdded={onAdded} onAskAgain={() => setAgreed(false)} /> : <Agree then="read this receipt" onAgreed={() => setAgreed(true)} onClose={onClose} />}
    </FullPage>
  );
}

/** Over everything on both layouts; 096 uses it for the consent. */
export function FullPage({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useHoldLayout();
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        close.current();
      }
      if (e.key === "Tab" && ref.current) {
        // What is under it stays there and must not be reached.
        const stops = focusables(ref.current);
        const [first, last] = [stops[0], stops[stops.length - 1]];
        const at = document.activeElement;
        if (!ref.current.contains(at) || (e.shiftKey ? at === first || at === ref.current : at === last)) {
          e.preventDefault();
          (e.shiftKey ? last : first)?.focus();
        }
      }
      // Before the form or the page under it hears of it.
      if (e.key === "Escape" || !(e.target instanceof HTMLInputElement)) e.stopPropagation();
    };
    window.addEventListener("keydown", onKey, true);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      if (opener && document.contains(opener)) opener.focus();
    };
  }, []);
  return createPortal(
    <div ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-label={title} data-modal="true" data-testid="read-receipt" className="fixed inset-0 z-50 overflow-y-auto bg-ground text-ink outline-none" onClick={(e) => e.stopPropagation()}>
      <div className="mx-auto flex min-h-full w-full max-w-[640px] flex-col gap-4 px-5 pb-8 pt-3">
        <div className="flex items-center justify-between gap-2">
          <h2 className="min-w-0 break-words font-heading text-lg font-semibold">{title}</h2>
          <button type="button" aria-label="Close" className="flex size-11 shrink-0 items-center justify-center rounded-md text-muted" onClick={onClose}>
            <Icon name="close" />
          </button>
        </div>
        {children}
      </div>
    </div>,
    document.body,
  );
}

// ---- agreeing ----

export function ConsentWords() {
  return (
    <>
      <p>{AI_CONSENT_INTRO}</p>
      <dl className="space-y-3">
        {AI_CONSENT.map(({ title, text }) => (
          <div key={title}>
            <dt className="font-semibold">{title}</dt>
            <dd className="text-muted">{text}</dd>
          </div>
        ))}
      </dl>
      <p>{AI_CONSENT_END}</p>
    </>
  );
}

/** `then`: what the button does next. */
export function Agree({ then, onAgreed, onClose }: { then: string; onAgreed: () => void; onClose: () => void }) {
  const qc = useQueryClient();
  const offline = useNeedsInternet();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const agree = async () => {
    setBusy(true);
    setError(null);
    try {
      await api("POST", "/ai/consent", { version: AI_CONSENT_VERSION });
      await qc.invalidateQueries({ queryKey: meKey });
      onAgreed();
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  };
  return (
    <section aria-label="Before the first use" className="space-y-4" data-testid="ai-consent">
      <ConsentWords />
      {error && <ErrorText>{error}</ErrorText>}
      <Button variant="primary" className="w-full" disabled={busy || offline !== null} onClick={() => void agree()}>
        I agree, {then}
      </Button>
      <Button className="w-full" onClick={onClose}>
        Not now
      </Button>
    </section>
  );
}

/** Account › Receipts and meal ideas, the same on both layouts. Nothing for whom it was never there. */
export function AiConsent() {
  const qc = useQueryClient();
  const { data: me } = useMe();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (!me?.ai) return null;
  const takeBack = async () => {
    setBusy(true);
    setError(null);
    try {
      await api("DELETE", "/ai/consent");
      await qc.invalidateQueries({ queryKey: meKey });
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-3 text-sm" data-testid="ai-consent-state">
      <ConsentWords />
      {me.ai.agreed ? (
        <>
          <p className="font-semibold">You agreed to this.</p>
          <Button disabled={busy} onClick={() => void takeBack()}>
            Take it back
          </Button>
        </>
      ) : (
        <p className="font-semibold">You have not agreed. The app asks you before the first use.</p>
      )}
      {error && <ErrorText>{error}</ErrorText>}
    </div>
  );
}

// ---- reading ----

async function ask(group: GroupDetail, source: Source): Promise<Reading> {
  const base = `/groups/${group.id}`;
  if (!(source instanceof File)) return api<Reading>("POST", `${base}/expenses/${source.expenseId}/receipts/${source.receiptId}/read`);
  const { blob, kind } = await prepareReceipt(source);
  if (kind !== "photo") throw new ApiError(400, "only_photos", "Only a photo can be read, not a PDF.");
  const form = new FormData();
  form.append("file", blob, "receipt.jpg");
  return api<Reading>("POST", `${base}/pantry/readings/`, form);
}

/** Once per opening and press. The other phone, or this one a moment ago, may be reading the same photo: then it waits. */
function useAsk(group: GroupDetail, source: Source) {
  const [round, setRound] = useState(0);
  const [found, setFound] = useState<Reading | null>(null);
  const [error, setError] = useState<unknown>(null);
  const what = useRef({ group, source });
  useEffect(() => {
    let over = false;
    let timer: ReturnType<typeof setTimeout>;
    const go = async (n: number) => {
      try {
        const answer = await ask(what.current.group, what.current.source);
        if (!over) setFound(answer);
      } catch (e) {
        if (over) return;
        if (e instanceof ApiError && e.code === "reading_running" && n < ASK_AT_MOST) timer = setTimeout(() => void go(n + 1), ASK_AGAIN_MS);
        else setError(e);
      }
    };
    void go(1);
    return () => {
      over = true;
      clearTimeout(timer);
    };
  }, [round]);
  const again = () => {
    setError(null);
    setRound((n) => n + 1);
  };
  return { found, error, again };
}

interface StepsProps {
  group: GroupDetail;
  source: Source;
  done?: Line[];
  onChanged: () => void;
  onClose: () => void;
  onAdded?: () => void;
  onAskAgain: () => void;
}

function Steps({ group, source, done, onChanged, onClose, onAdded, onAskAgain }: StepsProps) {
  const { found, error, again } = useAsk(group, source);
  const lists = useReceiptLists(group);
  const [added, setAdded] = useState<{ n: number; already: boolean } | null>(null);
  const code = error instanceof ApiError ? error.code : "";
  useEffect(() => {
    if (code === "ai_consent_needed") onAskAgain(); // the words have changed since, or it was taken back elsewhere
  }, [code, onAskAgain]);

  if (error !== null)
    return (
      <section aria-label="Not read" className="space-y-4" data-testid="reading-failed">
        <ErrorText>{errorText(error)}</ErrorText>
        {!FINAL.has(code) && (
          <Button variant="primary" className="w-full" onClick={again}>
            Try again
          </Button>
        )}
        <Button className="w-full" onClick={onClose}>
          Close
        </Button>
      </section>
    );
  if (found === null)
    return (
      <section aria-live="polite" className="flex flex-1 flex-col items-center justify-center gap-3 py-16 text-center" data-testid="reading">
        <span className="animate-pulse text-primary motion-reduce:animate-none">
          <Icon name="file" size={40} />
        </span>
        <p className="font-heading text-md font-semibold">Reading the receipt…</p>
        <p className="text-sm text-muted">This can take a minute. You can close this page and open the receipt again later.</p>
      </section>
    );
  const already = found.already || added?.already;
  if (already || added)
    return (
      <section className="space-y-4" data-testid="reading-added">
        <p role="status">{already ? "This receipt is in the pantry already. Nothing was added." : `${products(added!.n)} added to the pantry.`}</p>
        <Button
          variant="primary"
          className="w-full"
          onClick={() => {
            onClose();
            if (added && !added.already) onAdded?.();
          }}
        >
          Done
        </Button>
      </section>
    );
  const failed = [lists.list, lists.pantry].find((q) => q.isError && q.data === undefined);
  if (failed) return <LoadFailure label="the pantry" error={failed.error} retrying={failed.isFetching} onRetry={() => void failed.refetch()} />;
  if (!lists.list.data || !lists.pantry.data) return <LoadingBlock label="the pantry" />;
  return <Review reading={found} lists={lists} done={done} onChanged={onChanged} onAdded={(n, was) => setAdded({ n, already: was })} />;
}

// ---- checking ----

const products = (n: number) => (n === 1 ? "1 product" : `${n} products`);

interface Row extends ReviewLine {
  fields: Fields;
  /** Only a place somebody chose is sent, and remembered. */
  place?: Place;
}

const TITLES: [Group, string, string][] = [
  ["list", "On your list", "They leave the shopping list."],
  ["new", "New", ""],
  ["left", "Ticked, but not on the receipt", ""],
  ["home", "Already at home", "They came in a short time ago, so they are left out. Tick one to add it all the same."],
];

const ofReading = (reading: Reading): Row[] =>
  reading.lines.map((l, line) => ({ item: newId(), line, printed: l.printed, sure: l.sure, name: l.name, readAs: l.name, food: l.food, fields: fieldsOf(l) }));

export function differsText(d: Differs): string {
  const money = (cents: number) => `${formatMoney(cents)} ${d.currency}`;
  return `The receipt says ${money(d.receipt_cents)}, the expense ${money(d.expense_cents)}. Nothing was changed.${d.receipts > 1 ? ` It has ${d.receipts} receipts.` : ""}`;
}

function Review({ reading, lists: s, done, onChanged, onAdded }: { reading: Reading; lists: ReceiptLists; done?: Line[]; onChanged: () => void; onAdded: (n: number, already: boolean) => void }) {
  const offline = useNeedsInternet();
  const [rows, setRows] = useState<Row[]>(() => ofReading(reading));
  // What the other person ticks meanwhile must not move lines under somebody's finger.
  const [ticked] = useState(done ?? s.ticked);
  const [atHome] = useState(s.atHome);
  const [extra, setExtra] = useState<Record<string, Partial<Row>>>({});
  const [open, setOpen] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // In "Finish shopping" the whole shopping ends, also what the receipt does not have.
  const left: Row[] = (done ? notOnReceipt(rows, ticked) : []).map((line) => {
    const item = uids(line)[0];
    const about = s.aboutOf(line.name);
    return { item, sure: true, name: line.name, readAs: line.name, food: about.food, ticked: line, fields: fieldsOf({ ...line, place: about.place }), ...extra[item] };
  });
  const all = [...rows, ...left];
  const known = { ticked, atHome, mark: (name: string) => s.marked(name)?.food, today: s.today };
  const sorted = sortLines(all, known);
  const into = sorted.filter((x) => x.into);
  const wrong = into.filter((x) => typeof toTyped(x.row.fields) === "string");
  const unsure = sorted.filter((x) => !x.row.sure && x.group !== "notFood").length;

  const patch = (row: Row, p: Partial<Row>) => {
    onChanged();
    if (row.ticked) setExtra((now) => ({ ...now, [row.item]: { ...now[row.item], ...p } }));
    else setRows((now) => now.map((r) => (r.item === row.item ? { ...r, ...p } : r)));
  };
  /** A corrected name sorts its line only when the line is closed: moving it would take the cursor away while typing. */
  const toggle = (row: Row) => {
    const named = all.find((r) => r.item === open);
    if (named && named.fields.name !== named.name) patch(named, { name: named.fields.name, said: undefined });
    setOpen(open === row.item ? null : row.item);
  };
  const say = async (row: Row, food: boolean) => {
    if (!(await s.mark(row.fields.name, { food }))) return;
    patch(row, { said: food, name: row.fields.name });
    setOpen(null);
  };
  const add = async () => {
    setBusy(true);
    setError(null);
    const fields = new Map(all.map((r) => [r.item, r]));
    const values = ({ item }: ReviewLine) => {
      const row = fields.get(item)!;
      const typed = toTyped(row.fields);
      if (typeof typed === "string") throw new Error(typed); // the button is off while one is wrong
      const { name, amount_milli, unit, best_before } = typed;
      return { name, amount_milli, unit, best_before, place: row.place };
    };
    // A line that is still open has its new name only in its fields. What is ticked stays as it is on the screen.
    const shown = new Map(sorted.map((x) => [x.row.item, x.into]));
    const final = sortLines(all.map((r) => ({ ...r, name: r.fields.name, into: shown.get(r.item) })), known);
    try {
      const was = await s.confirm(reading.uid, confirmBody(final, values, s.today, done !== undefined));
      onAdded(final.filter((x) => x.into).length, was);
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  };

  const draw = (x: Sorted<Row>) => (
    <li key={x.row.item} data-testid="receipt-line">
      <OneLine x={x} open={open === x.row.item} onOpen={() => toggle(x.row)} onInto={(to) => patch(x.row, { into: to })} />
      {open === x.row.item && (
        <div className="space-y-3 px-4 pb-4">
          <ProductFields value={x.row.fields} onChange={(p) => patch(x.row, { fields: { ...x.row.fields, ...p }, sure: true })} />
          <HomeFields value={x.row.fields} onChange={(p) => patch(x.row, { fields: { ...x.row.fields, ...p }, place: p.place ?? x.row.place })} />
          <Button className="w-full" disabled={busy || !nameKey(x.row.fields.name)} onClick={() => void say(x.row, false)}>
            Not food
          </Button>
          <p className="text-xs text-muted">“Not food” is remembered: it never goes into the pantry.</p>
        </div>
      )}
    </li>
  );
  const notFood = sorted.filter((x) => x.group === "notFood");
  const nothing = !done && !(into.length > 0);
  return (
    <div className="space-y-5" data-testid="receipt-review">
      <div className="space-y-2">
        <p className="font-heading text-md font-semibold" data-testid="receipt-count">
          {products(sorted.length - notFood.length)}
          {unsure > 0 && `, ${unsure} to check`}
        </p>
        <p className="text-sm text-muted">Read by a computer. It can be wrong, so check it before you add it.</p>
        {reading.differs && (
          <Card variant="soft" className="break-words text-sm" role="note" data-testid="receipt-differs">
            {differsText(reading.differs)}
          </Card>
        )}
      </div>
      {TITLES.map(([group, title, hint]) => {
        const some = sorted.filter((x) => x.group === group);
        return (
          some.length > 0 && (
            <section key={group} aria-label={title} className="space-y-1.5">
              <h3 className="px-1 text-sm font-semibold text-muted">{title}</h3>
              {hint && <p className="px-1 text-sm text-muted">{hint}</p>}
              <List>{some.map(draw)}</List>
            </section>
          )
        );
      })}
      {notFood.length > 0 && (
        <section aria-label="Not for the pantry" className="space-y-1.5" data-testid="receipt-not-food">
          <h3 className="px-1 text-sm font-semibold text-muted">Not for the pantry</h3>
          <List>
            {notFood.map(({ row }) => (
              <li key={row.item} className="flex items-center gap-2 py-1 pl-4 pr-1">
                <span className="min-w-0 flex-1 break-words">
                  <span className="block text-md">{row.fields.name}</span>
                  {row.printed && <span className="block text-sm text-muted">{row.printed}</span>}
                </span>
                <Button variant="ghost" className="shrink-0 text-sm" aria-label={`${row.fields.name}: it is food`} disabled={busy} onClick={() => void say(row, true)}>
                  It is food
                </Button>
              </li>
            ))}
          </List>
        </section>
      )}
      {wrong.map(({ row }) => (
        <ErrorText key={row.item}>
          {row.printed ?? row.readAs}: {toTyped(row.fields) as string}
        </ErrorText>
      ))}
      {s.error && <ErrorText>{s.error}</ErrorText>}
      {error && <ErrorText>{error}</ErrorText>}
      {offline && <ErrorText>{offline}</ErrorText>}
      <div className="sticky bottom-0 -mx-5 border-t border-line bg-ground px-5 py-3">
        <Button variant="primary" className="w-full" disabled={busy || offline !== null || wrong.length > 0 || nothing} onClick={() => void add()}>
          {done ? (into.length > 0 ? `Add ${products(into.length)} and finish` : "Finish without adding") : `Add ${products(into.length)}`}
        </Button>
      </div>
    </div>
  );
}

function OneLine({ x: { row, into, since }, open, onOpen, onInto }: { x: Sorted<Row>; open: boolean; onOpen: () => void; onInto: (into: boolean) => void }) {
  const typed = toTyped(row.fields);
  const amount = typeof typed === "string" ? "" : amountText(typed);
  const place = PLACES.find(([p]) => p === row.fields.place)![1];
  const name = row.fields.name || row.printed || row.readAs;
  return (
    <div className="flex items-stretch">
      <label className="flex min-h-14 w-14 shrink-0 cursor-pointer items-center justify-center">
        <input type="checkbox" className="size-5" aria-label={`${name} into the pantry`} checked={into} onChange={(e) => onInto(e.target.checked)} />
      </label>
      <button type="button" aria-expanded={open} aria-label={`Correct ${name}`} onClick={onOpen} className="flex min-w-0 flex-1 items-center gap-2 py-2.5 pr-4 text-left">
        <span className="min-w-0 flex-1">
          <span className={`block break-words text-md ${into ? "font-semibold" : "text-muted"}`}>{name}</span>
          {row.printed && <span className="block break-words text-sm text-muted">{row.printed}</span>}
          <span className="block text-sm text-muted">{[amount, since ? `came in ${shortDay(since)}` : place].filter(Boolean).join(" · ")}</span>
          {!row.sure && (
            <span className="mt-0.5 inline-flex items-center gap-1 text-sm font-semibold text-owe" data-testid="please-check">
              <Icon name="warning" size={16} />
              Please check
            </span>
          )}
        </span>
        <span className={`shrink-0 text-muted ${open ? "rotate-180" : ""}`}>
          <Icon name="chevronDown" />
        </span>
      </button>
    </div>
  );
}

// ---- where it starts ----

/** "Read a receipt" with a new photo: on the pantry page, and in "Finish shopping" with what was ticked (`done`). */
export function ReadNewReceipt({ group, desktop, done, onAdded }: { group: GroupDetail; desktop: boolean; done?: Line[]; onAdded?: () => void }) {
  const reading = useReading(group);
  const offline = useNeedsInternet();
  const [file, setFile] = useState<File | null>(null);
  if (!reading) return null;
  const pick = ([first]: File[]) => first && setFile(first);
  return (
    <div className="space-y-1.5" data-testid="read-new-receipt">
      <div className="flex gap-2">
        {!desktop && <PickButton label="Take a photo" icon="camera" capture disabled={offline !== null} onFiles={pick} />}
        <PickButton label={desktop ? "Read a receipt" : "Choose a photo"} icon="paperclip" photos disabled={offline !== null} onFiles={pick} />
      </div>
      <p className="text-xs text-muted">{offline ?? "Photograph a receipt: its products go into the pantry after you checked them. The photo is not kept."}</p>
      {file && <ReadReceipt group={group} source={file} done={done} onClose={() => setFile(null)} onAdded={onAdded} />}
    </div>
  );
}
