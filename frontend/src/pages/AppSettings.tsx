import { Link, Navigate } from "react-router-dom";

import { useMe } from "../auth";
import Icon from "../components/Icon";
import { LoadingBlock } from "../components/ui";
import NotificationSettings from "./NotificationSettings";

const ROW = "flex min-h-11 items-center justify-between gap-2 rounded-card border border-line bg-card px-4 font-medium";

/**
 * App Settings on the phone (058): everything that is about you and your household, not one
 * group. Group settings (`/g/:id/settings`) keep only the group's own things.
 */
export default function AppSettings() {
  const { data: me } = useMe();
  // load-state: the shell's me query; RequireAccess already shows its failure.
  if (!me) return <LoadingBlock label="settings" className="m-5" />;
  if (!me.profile) return <Navigate to="/groups" replace />;
  return (
    <main className="space-y-4 px-5 pb-8 pt-5" data-testid="app-settings">
      <header className="flex items-center gap-2">
        <Link to="/groups" aria-label="Back to groups" className="flex size-11 items-center justify-center rounded-md text-muted">
          <Icon name="chevronLeft" />
        </Link>
        <h1 className="font-heading text-xl font-semibold">Settings</h1>
      </header>
      <nav className="space-y-2" aria-label="Settings">
        <Link to="/account" className={ROW} data-testid="settings-account-link">
          Account: email, password, main group, my data
          <Icon name="chevronRight" size={18} />
        </Link>
        <Link to="/settings/categories" className={ROW} data-testid="settings-categories-link">
          Categories
          <Icon name="chevronRight" size={18} />
        </Link>
        <Link to="/settings/bank-formats" className={ROW} data-testid="settings-bank-formats-link">
          Bank formats
          <Icon name="chevronRight" size={18} />
        </Link>
        <Link to="/import" className={ROW} data-testid="settings-import-link">
          Import from Splitwise or a bank
          <Icon name="chevronRight" size={18} />
        </Link>
      </nav>
      <NotificationSettings me={me} />
    </main>
  );
}
