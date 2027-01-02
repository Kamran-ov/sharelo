import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";

import { api, type GroupSummary } from "../api";
import { LoadFailure } from "../components/ui";
import { lastGroup, shortcutGroup } from "../lib/lastGroup";

/** `/add` (069 §8): the home-screen shortcut. Opens the add form in the last used group. */
export default function AddShortcut() {
  const groups = useQuery({ queryKey: ["groups"], queryFn: () => api<GroupSummary[]>("GET", "/groups/") });
  if (groups.isError) return <LoadFailure className="m-5" label="your groups" error={groups.error} retrying={groups.isFetching} onRetry={() => void groups.refetch()} />;
  if (!groups.data) return <p className="p-5 text-muted">Loading…</p>;
  const group = shortcutGroup(groups.data, lastGroup());
  if (!group) return <Navigate to="/groups" replace />;
  return <Navigate to={`/g/${group.id}/expenses`} replace state={{ addExpense: true }} />;
}

/** Runs `open` once for a page reached through the shortcut; the request is taken out of the history
 *  entry at once, so Back and reload do not open the form again. */
export function useAddRequest(open: (category?: number) => void) {
  const location = useLocation();
  const navigate = useNavigate();
  // `category`: after a shopping trip (093).
  const request = location.state as { addExpense?: boolean; category?: number } | null;
  const asked = request?.addExpense === true;
  useEffect(() => {
    if (!asked) return;
    navigate({ pathname: location.pathname, search: location.search, hash: location.hash }, { replace: true, state: null });
    open(request?.category);
  }, [asked]);
}
