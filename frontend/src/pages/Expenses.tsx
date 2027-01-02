import { useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useOutletContext } from "react-router-dom";

import { api, type Balances, type Schemas, type CategoryDefaults, type ExpenseRow, type GroupDetail, type ReviewList } from "../api";
import Icon from "../components/Icon";
import { ReceiptMark, useReceiptRefresh, type FormFile } from "../components/Receipts";
import { sendReceipts, stopUploads } from "../lib/receiptUploads";
import Toast, { NOTICE_MS, UNDO_MS } from "../components/Toast";
import { Amount, Button, Card, Fab, List, ListRow, LoadFailure, type Tone } from "../components/ui";
import { topCardParts } from "../lib/balances";
import { localToday, monthKey, monthLabel } from "../lib/dates";
import ExportButton from "../components/ExportButton";
import { chips, exportLine, fromSearch, personFigures, resultLine, withoutChip } from "../lib/expenseFilters";
import { shareText } from "../lib/expenseRows";
import type { FormValues } from "../lib/expenseBody";
import { formatMoney, parseAmount } from "../lib/money";
import { shareFor } from "../lib/presets";
import ExpenseSheet, { type SheetSubmit } from "./ExpenseSheet";
import { columnOf } from "../lib/expenseSort";
import FilterSheet from "./FilterSheet";
import ExpensePanel from "../desktop/ExpensePanel";
import { useIsDesktop } from "../desktop/useIsDesktop";
import { useAddRequest } from "./AddShortcut";
import { errorText, keptText, useExpenseActions } from "./useExpenseActions";
import { LastKnown } from "../components/Offline";
import { TripCard } from "../components/TripCard";
import { WaitingBlock } from "../components/Waiting";
import { useExpenseList, type AnyRow } from "./useExpenseList";
import { importPath } from "../lib/importRoute";
import { categoryStyle } from "../lib/categories";

interface Pending {
  tempId: number;
  description: string;
  date: string;
  category: number;
  cents: number | null;
  currency: string;
  preview: number | null;
}

type SheetState = { kind: "add"; n: number; draft?: Partial<FormValues>; draftFiles?: FormFile[]; copyOf?: ExpenseRow; error?: string | null } | { kind: "edit"; row: ExpenseRow } | null;

export { shareText };

const SHARE_TONE: Record<string, Tone> = { owe: "owe", lent: "owed" };

/** The row's share in words and money colour; the text is exactly shareText(). */
function ShareAmount({ row, me }: { row: ExpenseRow; me: number | null }) {
  if (me === null) return null;
  const share = shareFor(me, row.payers, row.splits, row.split_type);
  if (share.kind === "owe" || share.kind === "lent")
    return <Amount tone={SHARE_TONE[share.kind]} label={share.kind === "owe" ? "you owe" : "you lent"} figure={formatMoney(share.cents)} className="text-md" />;
  return <Amount tone="neutral" label={shareText(row, me)} className="text-sm font-medium" />;
}

const HERO_LINES = 3;

/** Overall balance (Balances' top-card words) and who owes whom, from GET balances/. */
function Hero({ data, me, name }: { data: Balances; me: number; name: (id: number) => string }) {
  const mine = data.members.find((m) => m.member_id === me);
  const card = topCardParts(mine?.net ?? 0);
  const lines = data.transfers
    .filter((t) => t.from_member === me || t.to_member === me)
    .map((t) => (t.to_member === me ? `${name(t.from_member)} owes you ${formatMoney(t.amount_cents)}` : `you owe ${name(t.to_member)} ${formatMoney(t.amount_cents)}`));
  return (
    <Card variant="hero" className="mt-1 flex flex-col gap-1 p-5" data-testid="hero">
      <span className="text-sm" data-testid="hero-label">
        Overall, {card.label}
      </span>
      {card.figure !== null && (
        <span className="break-words font-heading text-2xl font-semibold tracking-[-0.5px]" data-testid="hero-total">
          {card.figure} {data.currency}
        </span>
      )}
      {lines.slice(0, HERO_LINES).map((l) => (
        <span key={l} className="break-words text-sm" data-testid="hero-line">
          {l}
        </span>
      ))}
      {lines.length > HERO_LINES && <span className="text-sm">+{lines.length - HERO_LINES} more</span>}
    </Card>
  );
}

/** A solo group's hero (036): this group's spending in the current Rome month (owed = total). */
function SpentHero({ cents, currency }: { cents: number; currency: string }) {
  return (
    <Card variant="hero" className="mt-1 flex flex-col gap-1 p-5" data-testid="hero">
      <span className="text-sm" data-testid="hero-label">
        Spent this month
      </span>
      <span className="break-words font-heading text-2xl font-semibold tracking-[-0.5px]" data-testid="hero-total">
        {formatMoney(cents)} {currency}
      </span>
    </Card>
  );
}

/** Longer than any double tap, too short to notice. */
const SHIELD_MS = 400;

export { SOLO_JOINED } from "./useExpenseActions";

export default function Expenses() {
  const group = useOutletContext<GroupDetail>();
  const [sheet, setSheet] = useState<SheetState>(null);
  const [pending, setPending] = useState<Pending[]>([]);
  const [toast, setToast] = useState<{ id: number; message: string; until: number; plain?: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);
  const counter = useRef(0);
  const base = `/groups/${group.id}`;
  // 032: the URL is the filter state (search field, Filters sheet, chips, Insights links).
  const { me, canIncludeTrips, search, filters, filtered, setFilters, sort, applyFiltersAndSort, home, currency, list, tree, categoryName, parentName, memberName, personName, rows, totals, summary, source } = useExpenseList(group);
  const [filterSheet, setFilterSheet] = useState(false);
  const [text, setText] = useState(filters.q ?? "");
  const urlQ = filters.q ?? "";
  useEffect(() => setText(urlQ), [urlQ]);
  useEffect(() => {
    if (text.trim() === urlQ) return;
    const timer = setTimeout(() => setFilters({ ...fromSearch(search), q: text.trim() || undefined }), 300);
    return () => clearTimeout(timer);
  }, [text, urlQ, search, setFilters]);

  const bankRows = useQuery({ queryKey: ["bank-rows", group.id], queryFn: () => api<ReviewList>("GET", `${base}/bank-rows/`) });
  const toReview = bankRows.data?.rows.length ?? 0;
  const defaults = useQuery({ queryKey: ["defaults", group.id], queryFn: () => api<CategoryDefaults>("GET", `${base}/category-defaults/`) });

  const solo = group.is_solo;
  const balances = useQuery({ queryKey: ["balances", group.id], queryFn: () => api<Balances>("GET", `${base}/balances/`), retry: false, enabled: !solo });
  // 036: replaces the balances read in a solo group; default range = the current Rome month.
  const spent = useQuery({
    queryKey: ["spent", group.id],
    queryFn: () => api<Schemas["Analytics"]>("GET", `${base}/analytics/?by=member`),
    retry: false,
    enabled: solo,
  });
  // 033: a push opens `#expense-<id>`; scroll to that row once it is loaded (Recurring pattern).
  const { hash } = useLocation();
  useEffect(() => {
    if (rows.length > 0 && hash.startsWith("#expense-")) document.getElementById(hash.slice(1))?.scrollIntoView?.({ block: "center" });
  }, [hash, rows.length]);
  const activeChips = chips(
    filters,
    { category: (id) => tree.data?.find((p) => p.id === id)?.name ?? categoryName.get(id), payer: personName, group: (id) => rows.find((x) => x.group_id === id)?.group_name },
    localToday(),
  );

  const actions = useExpenseActions(group, defaults.data);
  // 087: a refusal comes back into the form only while this page still shows the group it was written in; after that
  // the expense stays in the list with its reason.
  const shownGroup = useRef<number | null>(null);
  useEffect(() => {
    shownGroup.current = group.id;
    return () => void (shownGroup.current = null);
  }, [group.id]);
  const stillHere = () => shownGroup.current === group.id;
  const sheetNow = useRef(sheet);
  useEffect(() => {
    sheetNow.current = sheet;
  }, [sheet]);
  const refreshReceipts = useReceiptRefresh();
  const { refresh } = actions;

  const openAdd = (state: { draft?: Partial<FormValues>; draftFiles?: FormFile[]; copyOf?: ExpenseRow; error?: string | null } = {}) => setSheet({ kind: "add", n: ++counter.current, ...state });
  useAddRequest((category) => openAdd(category === undefined ? {} : { draft: { category } }));
  // An add that failed while another form is open waits for it to close: neither text gets lost.
  const [refused, setRefused] = useState<{ draft: FormValues; draftFiles: FormFile[]; error: string }[]>([]);
  useEffect(() => {
    const [next, ...rest] = refused;
    if (sheet || !next) return;
    openAdd(next);
    setRefused(rest);
  }, [sheet, refused]);

  /** The 10 seconds start here, when the server has given the expense its id (069 §7). */
  const saved = (row: ExpenseRow, files: FormFile[]) => {
    setToast({ id: row.id, message: `Saved ${row.description}`, until: Date.now() + UNDO_MS });
    sendReceipts({ groupId: group.id, expenseId: row.id, description: row.description, refresh: refreshReceipts }, files);
    return refresh();
  };

  /** "Save and add another": the form waits for the answer and stays, emptied or as it was. */
  const addAnother = async (s: SheetSubmit): Promise<boolean> => {
    setBusy(true);
    try {
      const row = await actions.create(s, { open: stillHere });
      setSheet((cur) => (cur?.kind === "add" ? { ...cur, error: null } : cur));
      if (!row) {
        setToast({ id: -++counter.current, message: keptText(s.values.description.trim()), until: Date.now() + NOTICE_MS, plain: true });
        return true;
      }
      void saved(row, s.files);
      return true;
    } catch (e) {
      const next = await actions.reopenAfter(s.values, e);
      if (next.draft === s.values) setSheet((cur) => (cur?.kind === "add" ? { ...cur, error: next.error } : cur));
      else openAdd({ ...next, draftFiles: s.files }); // the group changed under the form (036)
      return false;
    } finally {
      setBusy(false);
    }
  };

  // Save sits where the page has its bottom navigation. The second tap of a double tap would land there,
  // leave the page and take Undo with it, so taps do nothing for a moment after the form closes. The shield lies above
  // the page and its navigation (z-10) and below the notice (z-30): Undo always answers.
  const [shield, setShield] = useState(false);
  useEffect(() => {
    if (!shield) return;
    const timer = setTimeout(() => setShield(false), SHIELD_MS);
    return () => clearTimeout(timer);
  }, [shield]);

  const add = async (s: SheetSubmit) => {
    if (s.another) return addAnother(s);
    const tempId = -++counter.current;
    const { values } = s;
    const form = sheet?.kind === "add" ? sheet.n : null;
    const isForm = (cur: SheetState) => cur?.kind === "add" && cur.n === form;
    // 087: the form goes only when the expense is safe, on this device or at the server. Until then closing the app
    // would lose it, and the person must see that it is not saved yet.
    let closed = false;
    const close = () => {
      if (closed) return;
      closed = true;
      setBusy(false);
      setSheet((cur) => (isForm(cur) ? null : cur));
      setShield(true);
    };
    const stored = () => {
      close();
      setPending((p) => [
        { tempId, description: values.description.trim(), date: values.date, category: values.category, cents: parseAmount(values.amountText), currency: values.currency, preview: s.foreignPreview },
        ...p,
      ]);
    };
    setBusy(true);
    try {
      const row = await actions.create(s, { stored, open: stillHere });
      close();
      if (row) await saved(row, s.files);
    } catch (e) {
      const back = await actions.reopenAfter(values, e);
      if (isForm(sheetNow.current) && back.draft === values) setSheet((cur) => (cur?.kind === "add" ? { ...cur, error: back.error } : cur));
      else {
        // Closed after storing, closed by hand, or the group changed under it (036): a new form with the text.
        setSheet((cur) => (isForm(cur) ? null : cur));
        setRefused((r) => [...r, { ...back, draftFiles: s.files }]);
      }
      if (!closed) setBusy(false);
    } finally {
      setPending((p) => p.filter((x) => x.tempId !== tempId));
    }
  };

  const edit = async (row: ExpenseRow, s: SheetSubmit) => {
    setBusy(true);
    setEditError(null);
    try {
      await actions.patch(row.id, s.body);
      await refresh();
      setSheet(null);
    } catch (e) {
      setEditError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const remove = async (row: ExpenseRow) => {
    setBusy(true);
    try {
      await actions.destroy(row.id);
      await refresh();
      setSheet(null);
    } catch (e) {
      setEditError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const undo = async () => {
    if (!toast) return;
    const { id } = toast;
    setToast(null);
    setSheet((cur) => (cur?.kind === "edit" && cur.row.id === id ? null : cur));
    stopUploads(id);
    try {
      await actions.destroy(id);
    } catch {
      // The expense still stands: say so and offer Undo again.
      setToast({ id, message: "Could not undo", until: Date.now() + UNDO_MS });
      return;
    }
    await refresh();
  };
  const closeToast = useCallback(() => setToast(null), []);
  // Inside an open form the notice sits above the fields, so it never covers Save.
  const notice = (inline: boolean) => toast && <Toast key={toast.id} message={toast.message} until={toast.until} inline={inline} onUndo={toast.plain ? undefined : () => void undo()} onDone={closeToast} />;

  type Item = { pending: Pending } | { row: AnyRow };
  // 057: month headers only under a date sort; any other sort keeps the server's order in one
  // list (pending rows first), since month totals mean nothing across it.
  const byDate = columnOf(sort) === "date";
  const unsorted: (Item & { date: string })[] = [...pending.map((p) => ({ pending: p, date: p.date })), ...rows.map((r) => ({ row: r, date: r.date }))];
  const items = byDate ? unsorted.sort((a, b) => (sort === "date" ? a.date.localeCompare(b.date) : b.date.localeCompare(a.date))) : unsorted;
  const months = byDate ? [...new Set(items.map((i) => monthKey(i.date)))] : [""];

  // 052: at >= 1024 px the same `open` shows the desktop side panel; the shell's top bar adds.
  const desktop = useIsDesktop();
  const Form = desktop ? ExpensePanel : ExpenseSheet;

  const open = (row: ExpenseRow) => {
    setEditError(null);
    setSheet({ kind: "edit", row });
  };

  return (
    <section className="px-5 pb-4">
      <TripCard group={group} />
      {solo && spent.data && <SpentHero cents={spent.data.total_cents ?? 0} currency={spent.data.currency} />}
      {!solo && balances.data && group.my_member_id !== null && <Hero data={balances.data} me={group.my_member_id} name={memberName} />}
      <LastKnown className="mt-2" groupId={group.id} reads={[solo ? `${base}/analytics/?by=member` : `${base}/balances/`]} />
      <WaitingBlock className="pt-4" groupId={group.id} />
      <Link to={`/g/${group.id}/bank-import`} className="mt-3 flex min-h-11 items-center justify-between gap-2 rounded-md border border-line bg-card px-4 text-sm font-medium">
        <span className="flex items-center gap-2">
          <Icon name="upload" size={18} />
          Import bank file
        </span>
        {toReview > 0 && (
          <span data-testid="to-review" className="rounded-pill bg-primary px-2.5 py-0.5 text-xs font-semibold text-on-primary">
            {toReview} to review
          </span>
        )}
      </Link>
      <div className="mt-3 flex gap-2">
        <input
          type="search"
          aria-label="Search expenses"
          placeholder="Search expenses"
          className="min-h-11 min-w-0 flex-1 rounded-md border border-line bg-card px-3 text-md text-ink"
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <Button onClick={() => setFilterSheet(true)} disabled={!tree.data}>
          Filters
        </Button>
        <ExportButton compact source={source} what={summary ? exportLine(summary, currency) : ""} disabled={!summary?.count} payments={!solo} />
      </div>
      {activeChips.length > 0 && (
        <ul className="mt-3 flex flex-wrap gap-2" aria-label="Active filters">
          {activeChips.map((c) => (
            <li key={c.key} data-testid={`chip-${c.key}`} className="flex min-h-9 max-w-full items-center gap-1 rounded-pill border border-highlight bg-highlight-soft pl-3 text-xs font-semibold text-ink">
              <span className="break-words">{c.label}</span>
              <button type="button" aria-label={`Remove filter ${c.label}`} className="flex size-9 shrink-0 items-center justify-center" onClick={() => setFilters(withoutChip(filters, c))}>
                ✕
              </button>
            </li>
          ))}
        </ul>
      )}
      {filtered && summary && (
        <p data-testid="result-bar" aria-live="polite" className="sticky top-0 z-10 -mx-5 mt-3 break-words border-b border-line-subtle bg-ground px-6 py-2.5 text-sm font-semibold">
          {resultLine(summary, solo, personFigures(summary, filters, personName))} {group.currency}
        </p>
      )}
      {list.isPending && <p className="pt-4 text-muted">Loading…</p>}
      {list.isError && <LoadFailure className="mt-4" label="expenses" error={list.error} retrying={list.isFetching} onRetry={() => void list.refetch()} />}
      {(tree.isError || defaults.isError) && (
        <LoadFailure
          className="mt-4"
          label="categories"
          error={tree.error ?? defaults.error}
          retrying={tree.isFetching || defaults.isFetching}
          onRetry={() => [tree, defaults].filter((q) => q.isError).forEach((q) => void q.refetch())}
        />
      )}
      {list.isSuccess && items.length === 0 && <p className="pt-4 text-muted">{filtered ? "No expenses match these filters." : "No expenses yet."}</p>}
      {list.isSuccess && items.length === 0 && !filtered && me.data?.profile && (
        <Link to={importPath("splitwise-csv", group.id)} data-testid="empty-splitwise-import" className="mt-2 inline-flex min-h-11 items-center gap-2 font-medium text-primary">
          <Icon name="upload" size={18} />
          Import from Splitwise
        </Link>
      )}
      {months.map((m) => (
        <div key={m} className={m === "" ? "pt-4" : undefined}>
          {m !== "" && (
            <h2 className="flex items-baseline justify-between gap-2 px-1 pb-2 pt-5" data-testid={`month-${m}`}>
              <span className="font-heading text-md font-semibold">{monthLabel(m)}</span>
              <span className="text-sm font-normal text-muted" data-testid={`month-total-${m}`}>
                {m in totals ? `${formatMoney(totals[m])} ${group.currency}` : ""}
              </span>
            </h2>
          )}
          <List>
            {items
              .filter((i) => m === "" || monthKey(i.date) === m)
              .map((item) =>
                "pending" in item ? (
                  <li key={item.pending.tempId} aria-busy="true" className="text-muted">
                    <ListRow
                      icon={categoryStyle(tree.data ?? [], item.pending.category).icon}
                      tile={categoryStyle(tree.data ?? [], item.pending.category).tile}
                      title={item.pending.description}
                      meta="saving…"
                      right={
                        <span className="text-sm">
                          {item.pending.preview !== null
                            ? `≈ ${formatMoney(item.pending.preview)} ${group.currency}`
                            : `${formatMoney(item.pending.cents ?? 0)} ${item.pending.currency}`}
                        </span>
                      }
                    />
                  </li>
                ) : item.row.group_id !== undefined && item.row.group_id !== group.id ? (
                  <li key={item.row.id} data-testid="expense-row" data-group={item.row.group_name}>
                    <ListRow
                      icon={categoryStyle(tree.data ?? [], item.row.category).icon}
                      tile={categoryStyle(tree.data ?? [], item.row.category).tile}
                      title={item.row.description}
                      meta={
                        <>
                          {item.row.group_name} · {categoryName.get(item.row.category) ?? ""} · {item.row.date}
                          {item.row.currency !== group.currency && (
                            <>
                              {" · "}
                              {formatMoney(item.row.amount_cents)} {item.row.currency}
                            </>
                          )}{" "}
                          <ReceiptMark row={item.row} />
                        </>
                      }
                      right={<span className="text-sm font-semibold">{formatMoney(item.row.home_amount_cents ?? item.row.amount_cents)} {group.currency}</span>}
                    />
                  </li>
                ) : (
                  <li
                    key={item.row.id}
                    id={`expense-${item.row.id}`}
                    data-testid="expense-row"
                    data-highlight={hash === `#expense-${item.row.id}` ? "true" : "false"}
                    className={`relative ${hash === `#expense-${item.row.id}` ? "bg-highlight-soft" : ""}`}
                  >
                    {item.row.recurring_rule != null && (
                      <Link
                        to={`/g/${group.id}/recurring#rule-${item.row.recurring_rule}`}
                        aria-label="Created by a recurring rule"
                        className="absolute bottom-1 left-1 z-10 flex size-11 items-end justify-start p-1 text-primary"
                      >
                        <Icon name="repeat" size={14} />
                      </Link>
                    )}
                    <button type="button" className="w-full text-left" onClick={() => open(item.row)}>
                      <ListRow
                        icon={categoryStyle(tree.data ?? [], item.row.category).icon}
                      tile={categoryStyle(tree.data ?? [], item.row.category).tile}
                        title={item.row.description}
                        meta={
                          <>
                            {categoryName.get(item.row.category) ?? ""} · {item.row.date}
                            {solo ? "" : " · "}
                            {solo ? "" : item.row.payers.length > 1 ? "multiple payers" : item.row.payers[0]?.member === group.my_member_id ? "you paid" : `${memberName(item.row.payers[0]?.member)} paid`}
                            {item.row.original_currency && item.row.original_currency !== group.currency && item.row.original_amount_cents != null && (
                              <>
                                {" · "}
                                {formatMoney(item.row.original_amount_cents)} {item.row.original_currency}
                              </>
                            )}{" "}
                            <ReceiptMark row={item.row} />
                          </>
                        }
                        right={
                          solo ? (
                            <span className="text-md font-medium tabular-nums">{formatMoney(item.row.amount_cents)}</span>
                          ) : (
                            <>
                              <span className="text-xs text-muted">{formatMoney(item.row.amount_cents)}</span>{" "}
                              <ShareAmount row={item.row} me={group.my_member_id} />
                            </>
                          )
                        }
                      />
                    </button>
                  </li>
                ),
              )}
          </List>
        </div>
      ))}
      {list.hasNextPage && (
        <Button className="mt-4 w-full" disabled={list.isFetchingNextPage} onClick={() => list.fetchNextPage()}>
          Load more
        </Button>
      )}
      {!desktop && (
        <div className="pointer-events-none sticky bottom-24 flex justify-end pt-4">
          <Fab
            label="Add expense"
            disabled={!tree.data || !defaults.data}
            onClick={() => openAdd()}
          />
        </div>
      )}

      {sheet && tree.data && defaults.data && (
        <Form
          key={sheet.kind === "edit" ? sheet.row.id : `add-${sheet.n}`}
          group={group}
          tree={tree.data}
          defaults={defaults.data}
          editing={sheet.kind === "edit" ? sheet.row : undefined}
          draft={sheet.kind === "add" ? sheet.draft : undefined}
          draftFiles={sheet.kind === "add" ? sheet.draftFiles : undefined}
          copyOf={sheet.kind === "add" ? sheet.copyOf : undefined}
          notice={notice(true)}
          onAddAgain={sheet.kind === "edit" ? () => openAdd({ copyOf: sheet.row }) : undefined}
          error={sheet.kind === "add" ? sheet.error : editError}
          busy={busy}
          onSubmit={(s) => (sheet.kind === "edit" ? edit(sheet.row, s) : add(s))}
          onDelete={sheet.kind === "edit" ? () => remove(sheet.row) : undefined}
          onClose={() => setSheet(null)}
        />
      )}
      {filterSheet && tree.data && (
        <FilterSheet
          group={group}
          tree={tree.data}
          value={filters}
          canIncludeTrips={canIncludeTrips}
          sort={sort}
          home={home}
          currency={currency}
          bounds={summary}
          onApply={(f, nextSort) => {
            setFilterSheet(false);
            applyFiltersAndSort({ ...f, q: filters.q }, nextSort);
          }}
          onClose={() => setFilterSheet(false)}
        />
      )}
      {!sheet && notice(false)}
      {shield && <div className="fixed inset-0 z-20" data-testid="tap-shield" aria-hidden="true" />}
    </section>
  );
}
