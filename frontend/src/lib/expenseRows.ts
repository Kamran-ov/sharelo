import type { ExpenseRow } from "../api";
import { formatMoney } from "./money";
import { shareFor } from "./presets";

/** My part of a row in words (012): the phone list's share text and the desktop "My share" column. */
export function shareText(row: ExpenseRow, me: number | null): string {
  if (me === null) return "";
  const share = shareFor(me, row.payers, row.splits, row.split_type);
  switch (share.kind) {
    case "owe":
      return `you owe ${formatMoney(share.cents)}`;
    case "lent":
      return `you lent ${formatMoney(share.cents)}`;
    case "personal":
      return "personal";
    case "settled":
      return "settled";
    case "not_involved":
      return "not involved";
  }
}

export const SPLIT_LABELS: Record<string, string> = {
  equal: "Equal",
  personal: "Personal",
  full_for_other: "Full for other",
  percentage: "Percent",
  exact: "Exact",
  shares: "Shares",
};

export const SOURCE_LABELS: Record<string, string> = {
  manual: "Manual",
  bank: "Bank",
  revolut: "Revolut",
  wise: "Wise",
  splitwise: "Splitwise",
  recurring: "Recurring ↻",
};
