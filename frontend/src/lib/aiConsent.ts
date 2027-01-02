/**
 * What somebody agrees to before Claude is used (095, 096). The server keeps which version it was (`backend/ai/consent.py`):
 * when these words say something new, raise both numbers, and everybody is asked again. `lib/legal.ts` says the same.
 */
export const AI_CONSENT_VERSION = 2;

export const AI_CONSENT: { title: string; text: string }[] = [
  {
    title: "Sent to read a receipt",
    text: "The photo, with everything printed on it: for example the shop, the time, or a name or number of a loyalty card. Also the product names of this group, so that the same words are used.",
  },
  {
    title: "Sent for meal ideas",
    text: "The products your group has at home with amounts and dates, its basics and its food rules (never use, diet, dislikes), what you choose on the page, titles of meals you did not want, and the language of your browser. Food rules can say something about health or beliefs. They are sent also when somebody else in the group typed them.",
  },
  { title: "Not sent", text: "Your name, your address, the names in the group, expenses and balances." },
  { title: "Why", text: "To turn the lines of a receipt into products, and your products into ideas for meals." },
  {
    title: "Afterwards",
    text: "Anthropic does not train its models with it and deletes it within 30 days; later, if the law requires it or misuse is suspected.",
  },
];
export const AI_CONSENT_INTRO = "Reading receipts and meal ideas use Claude, a service of the company Anthropic.";
export const AI_CONSENT_END = "Something is sent only when you press a button. You can take this back under Account.";
/** Next to the field for a food rule, for everybody who can type one, whether they agreed to anything or not (ADR 044). */
export const RULES_ARE_SENT = "These words are sent to Claude, a service of Anthropic, when somebody in this group asks for meal ideas. Add only what may be sent, and something about another person only if they agree.";
