// Ticket 055 §3: the editable tables of the desktop Settings screen — default split per category,
// budgets, shop rules (+ learned shops) and bank formats. Every request body is the phone's:
// `lib/defaultSplits.defaultsBody`, the budgets' `{amount_cents}`, `ShopRules.presetBody`.
import { endedNamed, restsText, sharingIds } from "../../lib/sharing";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState, type FormEvent, type ReactNode } from "react";

import { api, ApiError, type CategoryDefaults, type CategoryNode, type GroupDetail, type MerchantMemory, type ShopRule } from "../../api";
import { useServerZone } from "../../auth";
import AlwaysSkipped from "../../components/AlwaysSkipped";
import BudgetFields from "../../components/BudgetFields";
import { Button, ErrorText } from "../../components/ui";
import { splitLabel, type Params } from "../../lib/bankImport";
import { BUDGETS_INTRO, budgetSections, limitLabel, type BudgetSection } from "../../lib/budgets";
import { dateInZone } from "../../lib/dates";
import { choiceOf, defaultsBody, LABELS, type Choice } from "../../lib/defaultSplits";
import { formatMoney, parseAmountForSubmit } from "../../lib/money";
import { storedPercent } from "../../lib/presets";
import { budgetsKey, type BudgetOut } from "../../pages/budgetQueries";
import { budgetError, useNewBudget } from "../../pages/useNewBudget";
import { addRules, presetBody, whoInGroup, type AddRule, type Who } from "../../pages/ShopRules";
import DataTable, { type Column } from "../ui/DataTable";
import Dialog from "../ui/Dialog";
import { CellRefusal } from "../ui/EditableCell";
import { useCategories, pickerTree } from "../../lib/categories";

const errorText = (e: unknown, fallback = "Could not save") => (e instanceof ApiError ? e.detail || e.code : fallback);
const ACTION = "min-h-8 rounded-sm border border-line bg-card px-2 text-xs font-medium hover:bg-sunken disabled:opacity-50";
const SELECT = "h-8 rounded-sm border border-line bg-card px-2 text-sm text-ink disabled:opacity-50";

const useTree = (groupId: number) => useCategories(groupId);

export function SectionHead({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="space-y-1">
      <h2 className="font-heading text-lg font-semibold">{title}</h2>
      {children && <p className="text-sm text-muted">{children}</p>}
    </div>
  );
}

// ---- Categories: default split per category ---------------------------------------------------

type CategoryRow = { id: number; parent: string; name: string };

export function CategoriesSection({ group }: { group: GroupDetail }) {
  const qc = useQueryClient();
  const tree = useTree(group.id);
  const defaults = useQuery({ queryKey: ["defaults", group.id], queryFn: () => api<CategoryDefaults>("GET", `/groups/${group.id}/category-defaults/`) });
  const [saving, setSaving] = useState<number | null>(null);
  const [saved, setSaved] = useState<number | null>(null);
  const [error, setError] = useState<{ category: number; text: string } | null>(null);
  const rows = useMemo<CategoryRow[]>(() => pickerTree(tree.data ?? []).flatMap((p) => p.children.map((k) => ({ id: k.id, parent: p.name, name: k.name }))), [tree.data]);
  const me = group.my_member_id;
  // The sheet cannot honour these outside a 2-member group; keep them untouched instead of hiding them.
  const twoOnly = sharingIds(group).length !== 2;

  const save = async (category: number, choice: Choice, percent: number) => {
    if (!defaults.data) return;
    setSaving(category);
    setError(null);
    try {
      await api("PUT", `/groups/${group.id}/category-defaults/`, defaultsBody(defaults.data, category, choice, percent));
      await qc.invalidateQueries({ queryKey: ["defaults", group.id] });
      setSaved(category);
    } catch (e) {
      setError({ category, text: errorText(e) });
    } finally {
      setSaving(null);
    }
  };

  const columns: Column<CategoryRow>[] = [
    { id: "category", header: "Category", cell: (r) => <span className="break-words">{`${r.parent} › ${r.name}`}</span>, sortValue: (r) => `${r.parent} › ${r.name}` },
    {
      id: "split",
      header: "Default split",
      width: "22rem",
      cell: (r) => {
        const current = defaults.data?.[String(r.id)];
        const stored = choiceOf(current);
        const rests = endedNamed(group, current?.params);
        const choice = rests || (twoOnly && (stored === "custom" || stored === "all_other")) ? "kept" : stored;
        const percent = storedPercent(current?.params, me ?? 0) ?? 50;
        return (
          <div className="flex flex-wrap items-center gap-2 py-1" onClick={(e) => e.stopPropagation()} data-testid={`default-${r.id}`}>
            <select aria-label={`Default split for ${r.parent} › ${r.name}`} className={SELECT} value={choice} disabled={saving === r.id} onChange={(e) => void save(r.id, e.target.value as Choice, percent)}>
              {LABELS.filter(([c]) => !(twoOnly && (c === "all_other" || c === "custom"))).map(([c, label]) => (
                <option key={c} value={c}>
                  {label}
                </option>
              ))}
              {choice === "kept" && <option value="kept">Other (kept)</option>}
            </select>
            {choice === "custom" && (
              <input
                type="number"
                min={0}
                max={100}
                step={5}
                aria-label={`Payer's percent for ${r.name}`}
                className={`${SELECT} w-20`}
                defaultValue={percent}
                onBlur={(e) => void save(r.id, "custom", Number(e.target.value))}
              />
            )}
            {rests && <p className="w-full break-words text-xs text-muted">{restsText(rests)}</p>}
            {saved === r.id && <span className="text-xs text-primary">Saved</span>}
            {error?.category === r.id && <ErrorText className="w-full text-xs">{error.text}</ErrorText>}
          </div>
        );
      },
    },
  ];

  if (me === null) return <p className="text-muted">Default splits are set by the group's members.</p>;
  return (
    <div className="space-y-4">
      <SectionHead title="Categories">The split a new expense in each category starts with. Change it on the expense whenever it differs.</SectionHead>
      <DataTable
        label="Default split per category"
        rows={rows}
        rowKey={(r) => r.id}
        columns={columns}
        loading={tree.isPending || defaults.isPending}
        error={tree.error ?? defaults.error ?? undefined}
        onRetry={() => [tree, defaults].filter((q) => q.isError).forEach((q) => void q.refetch())}
        emptyText="No categories."
        rowLabel={(r) => `${r.parent} › ${r.name}`}
      />
    </div>
  );
}

// ---- Budgets ----------------------------------------------------------------------------------

export function BudgetsSection({ group }: { group: GroupDetail }) {
  const qc = useQueryClient();
  const tree = useTree(group.id);
  const list = useQuery({ queryKey: [...budgetsKey(group.id), "list"], queryFn: () => api<BudgetOut[]>("GET", `/groups/${group.id}/budgets/`) });
  const [confirm, setConfirm] = useState<BudgetOut | null>(null);
  const [busy, setBusy] = useState(false);
  const [rowError, setRowError] = useState<{ id: number; text: string } | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: budgetsKey(group.id) });
  const form = useNewBudget(group, refresh);

  // A tick shows at once and goes back when saving fails.
  const [ticked, setTicked] = useState<{ id: number; carry_over?: boolean; visible_to_others?: boolean } | null>(null);
  const change = async (b: BudgetOut, body: { carry_over: boolean } | { visible_to_others: boolean }) => {
    setTicked({ id: b.id, ...body });
    setBusy(true);
    setRowError(null);
    try {
      await api("PATCH", `/groups/${group.id}/budgets/${b.id}/`, body);
      await refresh();
    } catch (e) {
      setRowError({ id: b.id, text: budgetError(e) });
    } finally {
      setTicked(null);
      setBusy(false);
    }
  };

  const remove = async (b: BudgetOut) => {
    setBusy(true);
    setRowError(null);
    try {
      await api("DELETE", `/groups/${group.id}/budgets/${b.id}/`);
      setConfirm(null);
      await refresh();
    } catch (e) {
      setConfirm(null);
      setRowError({ id: b.id, text: `Could not delete: ${errorText(e, "Could not delete")}` });
    } finally {
      setBusy(false);
    }
  };

  const columnsOf = (key: BudgetSection["key"]): Column<BudgetOut>[] => {
    const editable = key !== "shared";
    const box = (b: BudgetOut, name: string, checked: boolean, save: (on: boolean) => void) => (
      <input type="checkbox" className="size-4" aria-label={`${name}: ${b.category_label}`} checked={checked} disabled={busy || !editable} onClick={(e) => e.stopPropagation()} onChange={(e) => save(e.target.checked)} />
    );
    return [
      { id: "category", header: "Category", cell: (b) => <span className="break-words font-medium">{b.category_label}</span>, sortValue: (b) => b.category_label },
      ...(key === "shared" ? [{ id: "person", header: "Whose", width: "8rem", cell: (b: BudgetOut) => b.person_name, sortValue: (b: BudgetOut) => b.person_name ?? "" }] : []),
      { id: "period", header: "Period", width: "8rem", cell: (b) => (b.period === "yearly" ? "Every year" : "Every month"), sortValue: (b) => b.period ?? "" },
      {
        id: "limit",
        header: `Limit (${group.currency})`,
        align: "end",
        width: "10rem",
        cell: (b) => <span data-testid="budget-limit">{formatMoney(b.amount_cents)}</span>,
        sortValue: (b) => b.amount_cents,
        ...(editable
          ? {
              edit: {
                kind: "amount" as const,
                value: (b: BudgetOut) => b.amount_cents,
                label: (b: BudgetOut) => `${limitLabel(b.period)} of ${b.category_label}`,
                save: async (b: BudgetOut, value: string | number) => {
                  try {
                    await api("PATCH", `/groups/${group.id}/budgets/${b.id}/`, { amount_cents: Number(value) });
                  } catch (e) {
                    // the phone's wording for the budget codes (029), shown under the cell
                    throw new CellRefusal(budgetError(e));
                  }
                  await refresh();
                },
              },
            }
          : {}),
      },
      { id: "carry", header: "Carry over", width: "7rem", cell: (b) => (b.period === "yearly" ? <span className="text-muted">–</span> : box(b, "Carry over", ticked?.id === b.id && ticked.carry_over !== undefined ? ticked.carry_over : !!b.carry_over, (on) => void change(b, { carry_over: on }))) },
      ...(key === "mine" ? [{ id: "visible", header: "Others see it", width: "8rem", cell: (b: BudgetOut) => box(b, "Others see it", ticked?.id === b.id && ticked.visible_to_others !== undefined ? ticked.visible_to_others : b.visible_to_others, (on) => void change(b, { visible_to_others: on })) }] : []),
      ...(editable
        ? [
            {
              id: "actions",
              header: "Actions",
              width: "10rem",
              cell: (b: BudgetOut) => (
                <div className="flex flex-col gap-1 py-1" onClick={(e) => e.stopPropagation()}>
                  <button type="button" className={`${ACTION} self-start border-danger text-danger`} aria-label={`Delete budget ${b.category_label}`} onClick={() => setConfirm(b)}>
                    Delete
                  </button>
                  {rowError?.id === b.id && <ErrorText className="text-xs">{rowError.text}</ErrorText>}
                </div>
              ),
            },
          ]
        : []),
    ];
  };
  const parts = budgetSections(list.data ?? []);
  const whole: BudgetSection = parts.find((p) => p.key === "group") ?? { key: "group", title: null, rows: [] };
  const others = parts.filter((p) => p.key !== "group");

  return (
    <div className="space-y-4">
      <SectionHead title="Budgets">{BUDGETS_INTRO}</SectionHead>
      {whole.title && <h3 className="text-sm font-semibold text-muted">{whole.title}</h3>}
      <DataTable
        label="Budgets"
        rows={whole.rows}
        rowKey={(b) => b.id}
        columns={columnsOf("group")}
        loading={list.isPending || tree.isPending}
        error={list.error ?? tree.error ?? undefined}
        onRetry={() => [list, tree].filter((q) => q.isError).forEach((q) => void q.refetch())}
        emptyText={others.length > 0 ? "No budgets of the whole group." : "No budgets yet. Add one below: pick a category and a limit."}
        rowLabel={(b) => b.category_label}
      />
      {others.map((part) => (
        <div key={part.key} className="space-y-2">
          <h3 className="text-sm font-semibold text-muted">{part.title}</h3>
          <DataTable label={part.title ?? ""} rows={part.rows} rowKey={(b) => b.id} columns={columnsOf(part.key)} rowLabel={(b) => b.category_label} />
        </div>
      ))}
      {tree.data && (
        <form className="space-y-3 rounded-card border border-line bg-card p-3" aria-label="New budget" onSubmit={form.submit}>
          <BudgetFields wide group={group} tree={tree.data} draft={form.draft} onChange={form.setDraft} />
          {form.error && <ErrorText>{form.error}</ErrorText>}
          <Button type="submit" variant="primary" className="min-h-10" disabled={form.saving}>
            Add budget
          </Button>
        </form>
      )}
      {confirm && (
        <Dialog title="Delete this budget?" confirmLabel="Delete it" danger busy={busy} onCancel={() => setConfirm(null)} onConfirm={() => void remove(confirm)}>
          Delete the budget for {confirm.category_label}? Expenses stay; only the limit goes.
        </Dialog>
      )}
    </div>
  );
}

// ---- Shop rules + learned shops ---------------------------------------------------------------

/** The phone RuleEditor's PATCH body (021) with one field changed: the rest as stored. */
export function shopRuleBody(group: GroupDetail, rule: AddRule, change: { match_text?: string; category?: number; who?: Who; percent?: number }) {
  const me = group.my_member_id ?? 0;
  const who = change.who ?? whoInGroup(group, rule);
  const percent = change.percent ?? storedPercent(rule.params as Params, me) ?? 50;
  return { match_text: change.match_text ?? rule.match_text, category: change.category ?? rule.category, ...presetBody(who, percent, rule) };
}

export function ShopRulesSection({ group }: { group: GroupDetail }) {
  const qc = useQueryClient();
  const zone = useServerZone();
  const tree = useTree(group.id);
  const rules = useQuery({ queryKey: ["shop-rules", group.id], queryFn: () => api<ShopRule[]>("GET", `/groups/${group.id}/shop-rules/`) });
  const [confirm, setConfirm] = useState<AddRule | null>(null);
  const [busy, setBusy] = useState(false);
  const [rowError, setRowError] = useState<{ id: number; text: string } | null>(null);
  const memberIds = sharingIds(group);
  const two = memberIds.length === 2;
  const refresh = () => qc.invalidateQueries({ queryKey: ["shop-rules", group.id] });

  const patch = async (rule: AddRule, change: Parameters<typeof shopRuleBody>[2]) => {
    await api("PATCH", `/groups/${group.id}/shop-rules/${rule.id}/`, shopRuleBody(group, rule, change));
    await refresh();
  };
  const patchInRow = async (rule: AddRule, change: Parameters<typeof shopRuleBody>[2]) => {
    setBusy(true);
    setRowError(null);
    try {
      await patch(rule, change);
    } catch (e) {
      setRowError({ id: rule.id, text: errorText(e) });
    } finally {
      setBusy(false);
    }
  };
  const remove = async (rule: ShopRule) => {
    setBusy(true);
    setRowError(null);
    try {
      await api("DELETE", `/groups/${group.id}/shop-rules/${rule.id}/`);
      setConfirm(null);
      await refresh();
    } catch (e) {
      setConfirm(null);
      setRowError({ id: rule.id, text: `Could not delete: ${errorText(e, "Could not delete")}` });
    } finally {
      setBusy(false);
    }
  };

  const columns: Column<AddRule>[] = [
    {
      id: "text",
      header: "Shop text",
      cell: (r) => <span className="break-words font-medium">{r.match_text}</span>,
      sortValue: (r) => r.match_text.toLocaleLowerCase(),
      edit: { kind: "text", value: (r) => r.match_text, label: (r) => `Shop text of ${r.match_text}`, save: (r, v) => patch(r, { match_text: String(v) }) },
    },
    {
      id: "category",
      header: "Category",
      cell: (r) => <span className="break-words">{r.category_name}</span>,
      sortValue: (r) => r.category_name ?? "",
      edit: { kind: "category", value: (r) => r.category, label: (r) => `Category of ${r.match_text}`, save: (r, v) => patch(r, { category: Number(v) }) },
    },
    {
      id: "split",
      header: "Split",
      width: "16rem",
      cell: (r) => {
        const who = whoInGroup(group, r);
        const rests = endedNamed(group, r.params);
        const me = group.my_member_id ?? 0;
        return (
          <div className="flex flex-wrap items-center gap-2 py-1" onClick={(e) => e.stopPropagation()}>
            <select aria-label={`Split of ${r.match_text}`} className={SELECT} value={who} disabled={busy} onChange={(e) => void patchInRow(r, { who: e.target.value as Who })}>
              <option value="half">{two ? "50/50" : "Equal"}</option>
              <option value="personal">Only me</option>
              {two && <option value="all_other">All the other</option>}
              {two && <option value="custom">Custom %</option>}
              {who === "kept" && <option value="kept">{splitLabel(r.preset, r.params as Params, me, memberIds)}</option>}
            </select>
            {rests && <p className="w-full break-words text-xs text-muted">{restsText(rests)}</p>}
            {who === "custom" && (
              <input
                type="number"
                min={0}
                max={100}
                step={5}
                aria-label={`Payer's percent for ${r.match_text}`}
                className={`${SELECT} w-20`}
                defaultValue={storedPercent(r.params as Params, me) ?? 50}
                onBlur={(e) => void patchInRow(r, { who: "custom", percent: Number(e.target.value) })}
              />
            )}
          </div>
        );
      },
    },
    { id: "used", header: "Last used", width: "8rem", cell: (r) => <span className="whitespace-nowrap tabular-nums">{r.last_used_at ? dateInZone(r.last_used_at, zone) : "—"}</span>, sortValue: (r) => r.last_used_at ?? "" },
    {
      id: "actions",
      header: "Actions",
      width: "10rem",
      cell: (r) => (
        <div className="flex flex-col gap-1 py-1" onClick={(e) => e.stopPropagation()}>
          <button type="button" className={`${ACTION} self-start border-danger text-danger`} aria-label={`Delete rule ${r.match_text}`} onClick={() => setConfirm(r)}>
            Delete
          </button>
          {rowError?.id === r.id && <ErrorText className="text-xs">{rowError.text}</ErrorText>}
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <div className="space-y-4">
        <SectionHead title="Shop rules">A bank row whose text contains a rule's shop text gets its category and split. Double-click a cell to edit it.</SectionHead>
        <DataTable
          label="Shop rules"
          rows={addRules(rules.data ?? [])}
          rowKey={(r) => r.id}
          columns={columns}
          loading={rules.isPending || tree.isPending}
          error={rules.error ?? tree.error ?? undefined}
          onRetry={() => [rules, tree].filter((q) => q.isError).forEach((q) => void q.refetch())}
          emptyText='No shop rules yet. Tick "Remember for this shop" when you review a bank file, or make one from a learned shop below.'
          tree={tree.data}
          rowLabel={(r) => r.match_text}
        />
      </div>
      {rules.data && <AlwaysSkipped group={group} rules={rules.data} />}
      <LearnedShopsTable group={group} />
      {confirm && (
        <Dialog title="Delete this shop rule?" confirmLabel="Delete it" danger busy={busy} onCancel={() => setConfirm(null)} onConfirm={() => void remove(confirm)}>
          Delete the rule for {confirm.match_text}? Rows already imported keep their category.
        </Dialog>
      )}
    </div>
  );
}

function LearnedShopsTable({ group }: { group: GroupDetail }) {
  const qc = useQueryClient();
  const learned = useQuery({ queryKey: ["merchants", group.id], queryFn: () => api<MerchantMemory[]>("GET", `/groups/${group.id}/merchants/`) });
  const [confirm, setConfirm] = useState<MerchantMemory | null>(null);
  const [running, setRunning] = useState<number | null>(null);
  const [rowError, setRowError] = useState<{ id: number; text: string } | null>(null);
  const run = async (id: number, call: () => Promise<unknown>) => {
    setRowError(null);
    setRunning(id);
    try {
      await call();
      setConfirm(null);
      await Promise.all([qc.invalidateQueries({ queryKey: ["merchants", group.id] }), qc.invalidateQueries({ queryKey: ["shop-rules", group.id] })]);
    } catch (e) {
      setConfirm(null);
      setRowError({ id, text: errorText(e, "Something went wrong") });
    } finally {
      setRunning(null);
    }
  };
  const columns: Column<MerchantMemory>[] = [
    {
      id: "shop",
      header: "Shop",
      cell: (m) => (
        <span className="flex min-w-0 flex-col">
          <span className="break-words font-medium">{m.description}</span>
          <span className="break-all text-xs text-muted">{m.merchant_key}</span>
        </span>
      ),
      sortValue: (m) => m.description.toLocaleLowerCase(),
    },
    { id: "category", header: "Category", cell: (m) => <span className="break-words">{m.category_name}</span>, sortValue: (m) => m.category_name },
    { id: "used", header: "Used", align: "end", width: "6rem", cell: (m) => `${m.times_used ?? 0}×`, sortValue: (m) => m.times_used ?? 0 },
    {
      id: "actions",
      header: "Actions",
      width: "14rem",
      cell: (m) => (
        <div className="flex flex-col gap-1 py-1" onClick={(e) => e.stopPropagation()}>
          <div className="flex flex-wrap gap-1">
            <button type="button" className={ACTION} disabled={running === m.id} aria-label={`Make ${m.description} a rule`} onClick={() => void run(m.id, () => api("POST", `/groups/${group.id}/merchants/${m.id}/make-rule`))}>
              Make it a rule
            </button>
            <button type="button" className={`${ACTION} border-danger text-danger`} aria-label={`Forget ${m.description}`} onClick={() => setConfirm(m)}>
              Forget
            </button>
          </div>
          {rowError?.id === m.id && <ErrorText className="text-xs">{rowError.text}</ErrorText>}
        </div>
      ),
    },
  ];
  return (
    <div className="space-y-4">
      <SectionHead title="Learned shops">What the bank review remembered by itself (030).</SectionHead>
      <DataTable
        label="Learned shops"
        rows={learned.data ?? []}
        rowKey={(m) => m.id}
        columns={columns}
        loading={learned.isPending}
        error={learned.error ?? undefined}
        onRetry={() => void learned.refetch()}
        emptyText="Nothing learned yet. Every Shared or Personal choice in a bank review is remembered here."
        rowLabel={(m) => m.description}
      />
      {confirm && (
        <Dialog title="Forget this shop?" confirmLabel="Forget it" danger busy={running === confirm.id} onCancel={() => setConfirm(null)} onConfirm={() => void run(confirm.id, () => api("DELETE", `/groups/${group.id}/merchants/${confirm.id}/`))}>
          Forget {confirm.description}? The next bank row from this shop gets no suggestion from history.
        </Dialog>
      )}
    </div>
  );
}

// ---- Bank formats -----------------------------------------------------------------------------

