/**
 * The words of the privacy page and the terms (084). Every fact that can differ per server comes from `GET /about/`; the
 * rest is what the code does. Two backend tests read this file: every table and every address the server calls needs its
 * sentence here (`tests/test_privacy_page.py`). The operator approves the texts (docs/ops.md "Privacy page and terms").
 */
import type { components } from "../api/types";

export type About = components["schemas"]["About"];

export interface Section {
  title: string;
  /** Paragraphs, then the list. */
  text?: string[];
  list?: string[];
}

/** Change it together with the words. */
export const UPDATED = "29 December 2026";

const count = (n: number) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
const days = (n: number) => `${n} ${n === 1 ? "day" : "days"}`;
const only = (on: boolean, line: string) => (on ? [line] : []);

/** Who runs the server; says so when nobody entered it. */
export const operatorName = (a: About) => a.operator_name ?? "The operator of this server has not entered a name yet";
const contact = (a: About) => (a.operator_contact ? `Contact: ${a.operator_contact}` : "The operator has not entered a contact yet.");

export function privacy(a: About): Section[] {
  return [
    {
      title: "Who runs this server",
      text: [
        `${operatorName(a)}. ${contact(a)}`,
        "Sharelo is a private project and free. This page describes what the program does with your data. Ask the operator if something is unclear, or if you want something corrected or deleted that you cannot change yourself.",
      ],
    },
    {
      title: "What is stored",
      list: [
        "Your account: email address, name, a scrambled form of your password that cannot be turned back, whether you sign in with Google, your settings, when you signed up and last signed in, and where you are signed in now.",
        "Your groups: their names, the names in them, expenses, who paid and who owes what, payments between people, notes, categories, recurring payments, budgets and trips.",
        "Receipts you add. The place a photo was taken at and other hidden details are removed. A PDF is kept as it is.",
        "Bank rows you import: date, amount, description and the other columns of the line. Only you see them until you turn them into an expense. The way you told Sharelo to read your bank's files, your shop rules, the shops it learned, and your own names and account numbers if you entered them.",
        "Payment details, if you enter them: your PayPal, Revolut or Wise name and your IBAN. Only somebody who owes you money in a group sees them.",
        "Devices that get notifications, and which reminders were already sent.",
        "Whom you matched to a Splitwise person in an import.",
      ],
    },
    {
      title: "Who can see it",
      text: [
        "The operator of this server can technically read everything in the database and all receipts, also your payment details. Nothing is encrypted against the operator. If you do not trust them with your spending, do not use this server.",
        "Everybody in a group sees its expenses, payments and receipts, also people who only opened the group's link. Personal budgets and bank rows are yours alone unless you share them.",
        "The operator's overview shows addresses and numbers such as how much space receipts take. It shows no expense.",
      ],
    },
    {
      title: "Which services get data",
      list: [
        ...only(a.behind_cloudflare, "Cloudflare carries every request between you and this server and can read it, including your network address."),
        a.hosting ? `The server and its disk: ${a.hosting}.` : "The operator has not entered yet where the server stands.",
        ...only(a.email_enabled, "Brevo sends the mails. It gets your address and the text of each mail."),
        ...only(
          a.push_enabled,
          "Notifications go through the service of your browser: Google, Mozilla, Apple or Microsoft. They know the device. The text, which can hold names and amounts, is encrypted on the way and only your device can read it.",
        ),
        ...only(a.google_enabled, "Google: the sign-in page loads Google's button. If you use it, Google tells us your address and name, and knows that you signed in here."),
        "Splitwise, only when you import with a key: the server asks Splitwise with your key. The key is not stored.",
        "Exchange rates come from the European Central Bank and from the public list currency-api (at jsDelivr or Cloudflare Pages). The server asks for days and currencies, and nothing about you.",
        "A monitoring service may be told that a nightly job ran, with counts such as how many recurring expenses were made. No names, no amounts.",
        "PayPal opens in your browser only when you press its button on the Pay page. The link holds the other person's PayPal name and the amount.",
      ],
      text: ["Nothing is sold, and nothing is given to anybody else. There are no ads, no tracking and no statistics service."],
    },
    {
      title: "On your device",
      text: [
        "One cookie keeps you signed in and one protects forms. Sharelo keeps the last lists and expenses that wait to be sent in the browser, so that it works without internet. Signing out removes them.",
      ],
    },
    ...(a.demo_enabled
      ? [
          {
            title: "The demo",
            text: [
              "The demo without an account is an invented household that only you see. It sends no mail and no notification. One more cookie opens it, and a scrambled form of your network address is kept with it, so that one network cannot use up all demos.",
              "After 24 hours all of it is deleted, also what you typed. It is in no backup. The operator can technically read it until then, so do not enter real data.",
            ],
          },
        ]
      : []),
    {
      title: "How long it is kept",
      list: [
        "Expenses, payments and groups: as long as the group exists. A group is deleted only together with the account of the person who is alone in it. A deleted expense is hidden, but stays in the database for just as long.",
        `A deleted receipt: ${days(a.receipt_days)}, then the file is erased.`,
        "For limits on sign-in and mails: a scrambled form of the address and your network address, for up to about a day.",
        "An account that was never confirmed and never used is deleted after 30 days. A mail comes 8 days before.",
        `Backups: ${days(a.backup_days)} on the server${a.backup_remote_days === null ? ". They do not leave it" : `, and ${days(a.backup_remote_days)} in a second place`}. Whatever you delete is still in the backups for that long.`,
      ],
    },
    {
      title: "Taking your data with you, and deleting it",
      text: [
        "Under Account you can download everything that concerns you, and delete your account at any time.",
        "Deleting removes your address, password, payment details, devices and settings, and every group that only you are in, with its receipts. In groups you share, your name and the expenses stay, because the balances of the others depend on them. They are no longer connected to an account.",
        `After that, backups still hold the old data for up to ${days(Math.max(a.backup_days, a.backup_remote_days ?? 0))}.`,
      ],
    },
  ];
}

export function terms(a: About): Section[] {
  const { limits } = a;
  return [
    {
      title: "What this is",
      text: [
        `Sharelo is a free service to write down shared expenses. It is run by a private person: ${operatorName(a)}. ${contact(a)}`,
        "Sharelo does not move money and is not a bank. Balances are only as right as what people enter. It is no financial or tax advice.",
      ],
    },
    {
      title: "No guarantee",
      text: [
        "The service comes as it is. It can have errors, be unavailable, lose data or end. The operator tries to announce an end in time, so that you can download your data.",
        "Keep your own copy of what matters to you. Under Account you can download everything.",
      ],
    },
    {
      title: "What you agree to",
      list: [
        "You enter only what you may share, about yourself and about others.",
        "You do nothing illegal with Sharelo, send nobody unwanted invitations or reminders, and do not try to break the server or read other people's data.",
        "You keep your password to yourself. Whoever has a group's link can open the group.",
      ],
    },
    {
      title: "Limits",
      text: [
        `So that one account cannot fill the server: ${count(limits.groups)} groups, ${count(limits.group_members)} people in a group, ${count(limits.expenses_per_day)} expenses a day, ${count(limits.import_rows)} imported rows a day and ${count(limits.receipt_mb)} MB of receipts. The operator can change them.`,
      ],
    },
    {
      title: "Blocking and deleting",
      text: [
        "The operator can block an account that breaks these terms or harms the server. The other people keep the group and its balances.",
        "An account that was never confirmed and never used is deleted after 30 days, with a mail 8 days before. You can delete yours at any time under Account.",
      ],
    },
    {
      title: "Changes",
      text: ["These terms can change. The date below says when they last did. If you do not agree, download your data and delete your account."],
    },
  ];
}
