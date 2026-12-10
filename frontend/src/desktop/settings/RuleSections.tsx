// Ticket 055 §3: the editable tables of the desktop Settings screen — default split per category,
// budgets, shop rules (+ learned shops) and bank formats. Every request body is the phone's:
// `lib/defaultSplits.defaultsBody`, the budgets' `{amount_cents}`, `ShopRules.presetBody`.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState, type FormEvent, type ReactNode } from "react";

import { api, ApiError, type BankFormat, type CategoryDefaults, type CategoryNode, type GroupDetail, type MerchantMemory, type ShopRule } from "../../api";
import { useServerZone } from "../../auth";
import { Button, ErrorText } from "../../components/ui";
import { splitLabel, type Params } from "../../lib/bankImport";
import { dateInZone } from "../../lib/dates";
import { choiceOf, defaultsBody, LABELS, type Choice } from "../../lib/defaultSplits";
import { formatMoney, parseAmountForSubmit } from "../../lib/money";
import { storedPercent } from "../../lib/presets";
import { budgetsKey, type BudgetOut } from "../../pages/budgetQueries";
import { ERRORS as BUDGET_ERRORS } from "../../pages/BudgetSettings";
import { presetBody, whoOf, type Who } from "../../pages/ShopRules";
import DesktopBankFormatWizard from "../screens/DesktopBankFormatWizard";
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
  const twoOnly = group.members.length !== 2;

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
        const choice = twoOnly && (stored === "custom" || stored === "all_other") ? "kept" : stored;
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

const budgetMessage = (e: unknown) => (e instanceof ApiError ? (BUDGET_ERRORS[e.code] ?? (e.detail || e.code)) : "Could not save");

export function BudgetsSection({ group }: { group: GroupDetail }) {
  const qc = useQueryClient();
  const tree = useTree(group.id);
  const list = useQuery({ queryKey: [...budgetsKey(group.id), "list"], queryFn: () => api<BudgetOut[]>("GET", `/groups/${group.id}/budgets/`) });
  const [confirm, setConfirm] = useState<BudgetOut | null>(null);
  const [busy, setBusy] = useState(false);
  const [rowError, setRowError] = useState<{ id: number; text: string } | null>(null);
  const [category, setCategory] = useState("");
  const [amount, setAmount] = useState("");
  const [addError, setAddError] = useState<string | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: budgetsKey(group.id) });

  const add = async (e: FormEvent) => {
    e.preventDefault();
    const cents = parseAmountForSubmit(amount);
    if (cents === null) return setAddError("Enter an amount like 400 or 400.00.");
    setBusy(true);
    setAddError(null);
    try {
      await api("POST", `/groups/${group.id}/budgets/`, { category: Number(category) || 0, amount_cents: cents });
      setCategory("");
      setAmount("");
      await refresh();
    } catch (err) {
      setAddError(budgetMessage(err));
    } finally {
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

  const columns: Column<BudgetOut>[] = [
    { id: "category", header: "Category", cell: (b) => <span className="break-words font-medium">{b.category_label}</span>, sortValue: (b) => b.category_label },
    {
      id: "limit",
      header: `Monthly limit (${group.currency})`,
      align: "end",
      width: "12rem",
      cell: (b) => <span data-testid="budget-limit">{formatMoney(b.amount_cents)}</span>,
      sortValue: (b) => b.amount_cents,
      edit: {
        kind: "amount",
        value: (b) => b.amount_cents,
        label: (b) => `Monthly limit of ${b.category_label}`,
        save: async (b, value) => {
          try {
            await api("PATCH", `/groups/${group.id}/budgets/${b.id}/`, { amount_cents: Number(value) });
          } catch (e) {
            // the phone's wording for the budget codes (029), shown under the cell
            throw new CellRefusal(budgetMessage(e));
          }
          await refresh();
        },
      },
    },
    {
      id: "actions",
      header: "Actions",
      width: "10rem",
      cell: (b) => (
        <div className="flex flex-col gap-1 py-1" onClick={(e) => e.stopPropagation()}>
          <button type="button" className={`${ACTION} self-start border-danger text-danger`} aria-label={`Delete budget ${b.category_label}`} onClick={() => setConfirm(b)}>
            Delete
          </button>
          {rowError?.id === b.id && <ErrorText className="text-xs">{rowError.text}</ErrorText>}
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-4">
      <SectionHead title="Budgets">A monthly limit per category: our shares, Home and linked trips. A change applies from this month on.</SectionHead>
      <DataTable
        label="Budgets"
        rows={list.data ?? []}
        rowKey={(b) => b.id}
        columns={columns}
        loading={list.isPending || tree.isPending}
        error={list.error ?? tree.error ?? undefined}
        onRetry={() => [list, tree].filter((q) => q.isError).forEach((q) => void q.refetch())}
        emptyText="No budgets yet. Add one below: pick a category and a monthly limit."
        rowLabel={(b) => b.category_label}
      />
      {tree.data && (
        <form className="flex flex-wrap items-end gap-2 rounded-card border border-line bg-card p-3" aria-label="New budget" onSubmit={add}>
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted">Category</span>
            <select aria-label="Budget category" className={`${SELECT} h-10`} value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="">Pick a category</option>
              {pickerTree(tree.data).map((p) => (
                <optgroup key={p.id} label={p.name}>
                  <option value={p.id}>{p.name} (all)</option>
                  {p.children.map((k) => (
                    <option key={k.id} value={k.id}>
                      {k.name}
                    </option>
                  ))}
                </optgroup>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted">Monthly limit</span>
            <input aria-label="Monthly limit" inputMode="decimal" className={`${SELECT} h-10 w-36 text-right`} value={amount} onChange={(e) => setAmount(e.target.value)} required />
          </label>
          <Button type="submit" variant="primary" className="min-h-10" disabled={busy}>
            Add budget
          </Button>
          {addError && <ErrorText className="w-full">{addError}</ErrorText>}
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
export function shopRuleBody(group: GroupDetail, rule: ShopRule, change: { match_text?: string; category?: number; who?: Who; percent?: number }) {
  const me = group.my_member_id ?? 0;
  const who = change.who ?? whoOf(rule);
  const percent = change.percent ?? storedPercent(rule.params as Params, me) ?? 50;
  return { match_text: change.match_text ?? rule.match_text, category: change.category ?? rule.category, ...presetBody(who, percent, rule) };
}

export function ShopRulesSection({ group }: { group: GroupDetail }) {
  const qc = useQueryClient();
  const zone = useServerZone();
  const tree = useTree(group.id);
  const rules = useQuery({ queryKey: ["shop-rules", group.id], queryFn: () => api<ShopRule[]>("GET", `/groups/${group.id}/shop-rules/`) });
  const [confirm, setConfirm] = useState<ShopRule | null>(null);
  const [busy, setBusy] = useState(false);
  const [rowError, setRowError] = useState<{ id: number; text: string } | null>(null);
  const two = group.members.length === 2;
  const memberIds = group.members.map((m) => m.id);
  const refresh = () => qc.invalidateQueries({ queryKey: ["shop-rules", group.id] });

  const patch = async (rule: ShopRule, change: Parameters<typeof shopRuleBody>[2]) => {
    await api("PATCH", `/groups/${group.id}/shop-rules/${rule.id}/`, shopRuleBody(group, rule, change));
    await refresh();
  };
  const patchInRow = async (rule: ShopRule, change: Parameters<typeof shopRuleBody>[2]) => {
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

  const columns: Column<ShopRule>[] = [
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
      sortValue: (r) => r.category_name,
      edit: { kind: "category", value: (r) => r.category, label: (r) => `Category of ${r.match_text}`, save: (r, v) => patch(r, { category: Number(v) }) },
    },
    {
      id: "split",
      header: "Split",
      width: "16rem",
      cell: (r) => {
        const who = whoOf(r);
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
          rows={rules.data ?? []}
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

export function BankFormatsSection({ group }: { group: GroupDetail }) {
  const qc = useQueryClient();
  const zone = useServerZone();
  const list = useQuery({ queryKey: ["bank-formats", group.id], queryFn: () => api<BankFormat[]>("GET", `/groups/${group.id}/bank-formats/`) });
  const [confirm, setConfirm] = useState<BankFormat | null>(null);
  const [editing, setEditing] = useState<{ format: BankFormat; file: File } | null>(null);
  const [busy, setBusy] = useState(false);
  const [rowError, setRowError] = useState<{ id: number; text: string } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["bank-formats", group.id] });

  const remove = async (f: BankFormat) => {
    setBusy(true);
    setRowError(null);
    try {
      await api("DELETE", `/groups/${group.id}/bank-formats/${f.id}/`);
      setConfirm(null);
      await refresh();
    } catch (e) {
      setConfirm(null);
      setRowError({ id: f.id, text: errorText(e, "Could not delete") });
    } finally {
      setBusy(false);
    }
  };

  if (editing)
    return (
      <DesktopBankFormatWizard
        group={group}
        file={editing.file}
        mode={{ kind: "edit", format: editing.format }}
        stage={false}
        onDone={() => {
          setNotice(`${editing.format.name} saved.`);
          setEditing(null);
        }}
        onClose={() => setEditing(null)}
      />
    );

  const columns: Column<BankFormat>[] = [
    {
      id: "name",
      header: "Bank",
      cell: (f) => <span className="break-words font-medium">{f.name}</span>,
      sortValue: (f) => f.name.toLocaleLowerCase(),
      edit: {
        kind: "text",
        value: (f) => f.name,
        label: (f) => `Name of ${f.name}`,
        save: async (f, v) => {
          await api("PATCH", `/groups/${group.id}/bank-formats/${f.id}/`, { name: String(v) });
          await refresh();
        },
      },
    },
    { id: "columns", header: "Columns", cell: (f) => <span className="break-words text-sm text-muted">{f.columns.join(" · ")}</span> },
    { id: "used", header: "Last used", width: "8rem", cell: (f) => <span className="whitespace-nowrap tabular-nums">{f.last_used_at ? dateInZone(f.last_used_at, zone) : "—"}</span>, sortValue: (f) => f.last_used_at ?? "" },
    {
      id: "actions",
      header: "Actions",
      width: "14rem",
      cell: (f) => (
        <div className="flex flex-col gap-1 py-1" onClick={(e) => e.stopPropagation()}>
          <div className="flex flex-wrap gap-1">
            <label className={`${ACTION} inline-flex cursor-pointer items-center`}>
              Edit with a file
              <input
                type="file"
                accept=".csv,text/csv"
                aria-label={`Edit ${f.name} with a file from this bank`}
                className="sr-only"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) setEditing({ format: f, file });
                  e.target.value = "";
                }}
              />
            </label>
            <button type="button" className={`${ACTION} border-danger text-danger`} aria-label={`Delete ${f.name}`} onClick={() => setConfirm(f)}>
              Delete
            </button>
          </div>
          {rowError?.id === f.id && <ErrorText className="text-xs">{rowError.text}</ErrorText>}
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-4" data-testid="bank-formats">
      <SectionHead title="Bank formats">Banks other than Revolut and Wise, mapped once in the import wizard.</SectionHead>
      {notice && <p className="text-sm text-muted">{notice}</p>}
      <DataTable
        label="Bank formats"
        rows={list.data ?? []}
        rowKey={(f) => f.id}
        columns={columns}
        loading={list.isPending}
        error={list.error ?? undefined}
        onRetry={() => void list.refetch()}
        emptyText="None yet. Upload a CSV from a bank other than Revolut or Wise to set one up."
        rowLabel={(f) => f.name}
      />
      {confirm && (
        <Dialog title="Delete this bank format?" confirmLabel="Delete" danger busy={busy} onCancel={() => setConfirm(null)} onConfirm={() => void remove(confirm)}>
          Delete {confirm.name}? Files from this bank will open the wizard again. Rows already imported stay.
        </Dialog>
      )}
    </div>
  );
}

