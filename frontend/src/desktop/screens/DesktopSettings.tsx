import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Link, Navigate, useOutletContext, useSearchParams } from "react-router-dom";

import { api, ApiError, type GroupDetail, type Me, type RecurringStatus } from "../../api";
import { useMe, useServerZone } from "../../auth";
import { GroupTypeCard } from "../../components/groupList";
import Icon from "../../components/Icon";
import { ErrorText, LoadFailure, LoadingBlock } from "../../components/ui";
import { dateInZone } from "../../lib/dates";
import { versionText } from "../../lib/version";
import { useHomeId } from "../../pages/budgetQueries";
import { groupKey } from "../../pages/GroupShell";
import NotificationSettings from "../../pages/NotificationSettings";
import { EmailOffBanner, VerifyEmailGate } from "../../pages/Settings";
import { AccountSection, DangerSection, ExportSection, MainGroupSection } from "../settings/AccountSections";
import { MembersSection } from "../settings/MembersSection";
import { BankFormatsSection, BudgetsSection, CategoriesSection, SectionHead, ShopRulesSection } from "../settings/RuleSections";

export interface SettingsSection {
  key: string;
  label: string;
  render: () => ReactNode;
}

/**
 * Which sections a person sees (055 §3): group sections inside a group, account sections with a
 * profile, Budgets only in the main group (budgets live there, 029). The order is the list's.
 */
export function settingsSections(group: GroupDetail | null, me: Me | undefined, homeId: number | null): SettingsSection[] {
  const profile = me?.profile ?? null;
  const out: SettingsSection[] = [];
  if (group) {
    out.push({ key: "members", label: "Members", render: () => <MembersSection group={group} /> });
    if (group.my_member_id !== null) out.push({ key: "categories", label: "Categories", render: () => <CategoriesSection group={group} /> });
    if (homeId === group.id) out.push({ key: "budgets", label: "Budgets", render: () => <BudgetsSection group={group} /> });
    out.push({ key: "shop-rules", label: "Shop rules", render: () => <ShopRulesSection group={group} /> });
    out.push({ key: "bank-formats", label: "Bank formats", render: () => <BankFormatsSection group={group} /> });
    if (profile) out.push({ key: "imports", label: "Imports", render: () => <ImportsSection group={group} /> });
  }
  if (profile && me?.push_public_key) out.push({ key: "notifications", label: "Notifications", render: () => <NotificationsSection me={me} /> });
  if (group) out.push({ key: "group", label: "Group", render: () => <GroupSection group={group} /> });
  if (profile && me) {
    out.push({ key: "account", label: "Account", render: () => <AccountSection profile={profile} /> });
    out.push({ key: "main-group", label: "Main group", render: () => <MainGroupSection profile={profile} /> });
    out.push({ key: "export", label: "Data export", render: () => <ExportSection /> });
    out.push({ key: "danger", label: "Danger zone", render: () => <DangerSection profile={profile} googleEnabled={me.google_enabled} /> });
  }
  return out;
}

function ImportsSection({ group }: { group: GroupDetail }) {
  const LINK = "flex min-h-11 max-w-xl items-center justify-between gap-2 rounded-card border border-line bg-card px-4 font-medium";
  return (
    <div className="space-y-4" data-testid="splitwise-import-block">
      <SectionHead title="Imports">Bring your Splitwise history into this app. Bank files are imported from the Import page of each group.</SectionHead>
      <Link to="/import/splitwise" data-testid="splitwise-api-import-link" className={LINK}>
        From Splitwise with your API key (exact, recommended)
        <Icon name="chevronRight" size={18} />
      </Link>
      <Link to={`/g/${group.id}/splitwise-import`} data-testid="splitwise-import-link" className={LINK}>
        From a Splitwise CSV export
        <Icon name="chevronRight" size={18} />
      </Link>
    </div>
  );
}

function NotificationsSection({ me }: { me: Me }) {
  return (
    <div className="max-w-xl space-y-4">
      <NotificationSettings me={me} />
    </div>
  );
}

function GroupSection({ group }: { group: GroupDetail }) {
  const qc = useQueryClient();
  const { data: me } = useMe();
  const zone = useServerZone();
  const toggle = useMutation({
    mutationFn: (active: boolean) => api("POST", `/groups/${group.id}/link`, { active }),
    onSuccess: () => qc.invalidateQueries({ queryKey: groupKey(String(group.id)) }),
  });
  const status = useQuery({
    queryKey: ["recurring-status", group.id],
    queryFn: () => api<RecurringStatus>("GET", `/groups/${group.id}/recurring/status/`),
  });
  const lastRun = status.data ? (status.data.last_run_at ? dateInZone(status.data.last_run_at, zone) : "never") : "…";
  const toggleError = toggle.error instanceof ApiError ? toggle.error.detail || toggle.error.code : null;
  return (
    <div className="max-w-xl space-y-4">
      <SectionHead title="Group" />
      <GroupTypeCard group={group} />
      {group.link_active !== null && (
        <div className="space-y-2 rounded-card border border-line bg-card p-4">
          <label className="flex min-h-11 items-center gap-3">
            <input type="checkbox" className="size-5" checked={group.link_active} disabled={toggle.isPending} onChange={(e) => toggle.mutate(e.target.checked)} />
            <span>Linked to Home</span>
          </label>
          <p className="text-sm text-muted">While linked, your share of this group counts in your Home Insights and budgets.</p>
          {toggleError && <ErrorText>{toggleError}</ErrorText>}
        </div>
      )}
      <p className="text-sm text-muted" data-testid="recurring-status">
        Recurring expenses are created by the daily job; last run: {status.isError ? "unknown" : lastRun}
      </p>
      {status.isError && <LoadFailure label="the daily job status" error={status.error} retrying={status.isFetching} onRetry={() => void status.refetch()} />}
      <p className="text-xs text-muted" data-testid="app-version">
        {versionText(me?.version)}
      </p>
    </div>
  );
}

/**
 * Settings on desktop (055 §3): the section list on the left, the section on the right; the
 * section lives in `?section=` (reload and Back keep it; an unknown key shows the first).
 */
export function SettingsScreen({ group, title }: { group: GroupDetail | null; title: string }) {
  const { data: me } = useMe();
  const homeId = useHomeId();
  const [params, setParams] = useSearchParams();
  // load-state: the shell's me query; RequireAccess already shows its failure.
  if (!me) return <LoadingBlock label="settings" className="m-6" />;
  const sections = settingsSections(group, me, homeId);
  const wanted = params.get("section");
  const current = sections.find((s) => s.key === wanted) ?? sections[0];
  const pick = (key: string) =>
    setParams(
      (p) => {
        const next = new URLSearchParams(p);
        next.set("section", key);
        return next;
      },
      { replace: false },
    );
  return (
    <section data-desktop-screen="settings" className="flex flex-col gap-4 pt-4 pb-10" aria-label={title}>
      <h1 className="font-heading text-xl font-semibold">{title}</h1>
      <EmailOffBanner me={me} />
      <VerifyEmailGate me={me} />
      {sections.length === 0 ? ( // load-state: a computed list (guest session), not a query result
        <p className="text-muted">Nothing to set here on a guest session. Create an account to keep your groups.</p>
      ) : (
        <div className="grid grid-cols-[14rem_minmax(0,1fr)] items-start gap-8">
          <nav aria-label="Settings sections" className="sticky top-[calc(var(--topbar-height)+var(--space-4))]">
            <ul className="space-y-0.5">
              {sections.map((s) => (
                <li key={s.key}>
                  <button
                    type="button"
                    aria-current={s.key === current.key ? "page" : undefined}
                    className={`flex min-h-10 w-full items-center rounded-md px-3 text-left text-sm ${s.key === current.key ? "bg-sunken font-semibold text-ink" : "text-muted hover:bg-sunken hover:text-ink"}`}
                    onClick={() => pick(s.key)}
                    data-testid={`settings-nav-${s.key}`}
                  >
                    {s.label}
                  </button>
                </li>
              ))}
            </ul>
          </nav>
          <div className="min-w-0" data-testid={`settings-section-${current.key}`} key={current.key}>
            {current.render()}
          </div>
        </div>
      )}
    </section>
  );
}

/** `/g/:id/settings` on desktop: the group's sections and the account's. */
export default function DesktopSettings() {
  const group = useOutletContext<GroupDetail>();
  return <SettingsScreen group={group} title={`${group.name} · Settings`} />;
}

/** `/account` on desktop: the account sections only (no group is open). */
export function DesktopAccount() {
  const { data: me } = useMe();
  // As the phone page: a session without a profile has no account to show (043).
  if (me && !me.profile) return <Navigate to="/login" replace />;
  return <SettingsScreen group={null} title="Account" />;
}
