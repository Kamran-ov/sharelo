/**
 * What somebody agrees to before a receipt is read (095). The server keeps which version it was (`backend/ai/consent.py`):
 * when these words say something new, raise both numbers, and everybody is asked again. `lib/legal.ts` says the same.
 */
export const AI_CONSENT_VERSION = 1;

export const AI_CONSENT: { title: string; text: string }[] = [
  {
    title: "Sent",
    text: "This photo, with everything printed on it: for example the shop, the time, or a name or number of a loyalty card. Also the product names of this group, so that the same words are used.",
  },
  { title: "Not sent", text: "Your name, your address, the names in the group, expenses and balances." },
  { title: "Why", text: "To turn the lines of the receipt into products." },
  {
    title: "Afterwards",
    text: "Anthropic does not train its models with it and deletes it within 30 days; later, if the law requires it or misuse is suspected.",
  },
];
export const AI_CONSENT_INTRO = "Reading receipts uses Claude, a service of the company Anthropic.";
export const AI_CONSENT_END = "A photo is sent only when you press the button. You can take this back under Account.";
