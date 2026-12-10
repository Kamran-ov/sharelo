/**
 * Ticket 053: the one rule for an inline amount edit in a desktop table (expenses and recurring
 * rules). A refused row says why and sends nothing; the panel is where such a row changes.
 *
 * - `exact`: the shares are typed amounts and cannot follow a new total;
 * - more than one payer: the PATCH body carries one `payer_member` and would collapse the payers
 *   (the server refuses a multi-payer amount change without payers+splits anyway);
 * - foreign: the shown amount is the converted one, the stored original is what changes.
 *
 * Every other split type re-derives from its stored split type on the server (039).
 */
export interface AmountShape {
  split_type: string;
  payerCount: number;
  foreign: boolean;
}

export const EXACT_REASON = "Change the amounts in the panel";
export const PAYERS_REASON = "Several people paid — change it in the panel";
export const FOREIGN_REASON = "Foreign amount — change it in the panel";

export function inlineAmountBlock(shape: AmountShape): string | null {
  if (shape.split_type === "exact") return EXACT_REASON;
  if (shape.payerCount > 1) return PAYERS_REASON;
  if (shape.foreign) return FOREIGN_REASON;
  return null;
}
