// Ticket 076: a rule stops when it needs somebody whose access ended. The others are told in every
// tab until one of them decides: change it and resume, keep it paused, or delete it.
import { Link, useLocation } from "react-router-dom";

import type { GroupDetail } from "../api";
import type { RuleLike } from "../lib/ruleBody";
import { Card } from "./ui";

type Paused = NonNullable<GroupDetail["paused_rules"]>[number];

const nameIn = (group: GroupDetail, id: number) => group.members.find((m) => m.id === id)?.display_name ?? "?";

const list = (names: string[]) => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`);

/** One sentence per person, in the words of the push; rules that only wait for Resume have their own. */
export function pausedSentences(group: GroupDetail): string[] {
  const rules: Paused[] = group.paused_rules ?? []; // an answer saved on the device before 076 has none
  return [...new Set(rules.map((r) => r.member))].flatMap((member) =>
    [true, false].flatMap((needsChange) => {
      const theirs = rules.filter((r) => r.member === member && r.needs_change === needsChange);
      if (theirs.length === 0) return [];
      const what = `${list(theirs.map((r) => r.description))} ${theirs.length === 1 ? "is" : "are"}`;
      return [needsChange ? `${what} paused: ${nameIn(group, member)} no longer has access.` : `${what} still paused since ${nameIn(group, member)}'s access ended.`];
    }),
  );
}

export function PausedRulesCard({ group, className = "" }: { group: GroupDetail; className?: string }) {
  const { pathname } = useLocation();
  const sentences = pausedSentences(group);
  if (sentences.length === 0) return null;
  const recurring = `/g/${group.id}/recurring`;
  return (
    <Card variant="soft" className={`space-y-2 ${className}`} role="region" aria-label="Paused recurring expenses">
      {sentences.map((s) => (
        <p key={s} className="break-words text-sm font-medium">
          {s}
        </p>
      ))}
      <p className="break-words text-sm">No expenses are created until somebody decides.</p>
      {pathname !== recurring && (
        <Link to={recurring} className="inline-flex min-h-11 items-center font-medium text-primary underline">
          Open Recurring
        </Link>
      )}
    </Card>
  );
}

/** On the rule itself: why it is paused, and what to do first. */
export function PausedReason({ group, rule }: { group: GroupDetail; rule: RuleLike }) {
  if (rule.paused_for == null) return null;
  const name = nameIn(group, rule.paused_for);
  const needsChange = (group.paused_rules ?? []).find((r) => r.id === rule.id)?.needs_change ?? false;
  return (
    <p className="break-words text-sm" data-testid="paused-reason">
      {needsChange ? `Paused because ${name} no longer has access. Choose somebody else, then resume.` : `Paused when ${name}'s access ended. You can resume it.`}
    </p>
  );
}
