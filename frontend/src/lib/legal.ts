/**
 * The words of the privacy page and the terms (084, 090). Every fact that can differ per server comes from `GET /about/`;
 * the rest is what the code does. Two backend tests read this file: every table and every address the server calls needs
 * its sentence here (`tests/test_privacy_page.py`). The operator approves the texts (docs/ops.md "Privacy page and terms").
 */
import type { components } from "../api/types";

export type About = components["schemas"]["About"];

export interface Section {
  title: string;
  /** Drawn after the list. */
  text?: string[];
  list?: string[];
}

/** Change it together with the words. */
export const UPDATED = "2 January 2027";

const count = (n: number) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
const days = (n: number) => `${n} ${n === 1 ? "day" : "days"}`;
const only = (on: boolean, line: string) => (on ? [line] : []);
/** Ends with one full stop, also for "Example S.r.l." */
const sentence = (text: string) => (text.endsWith(".") ? text : `${text}.`);
const and = (names: string[]) => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`);

/** Who runs the server, a line each. A missing name or contact is said; the address and the number are optional. */
function operator(a: About): string[] {
  return [
    a.operator_name ? sentence(a.operator_name) : "The operator of this server has not entered a name yet.",
    ...(a.operator_address ? [sentence(`Address: ${a.operator_address}`)] : []),
    ...(a.operator_register ? [sentence(`Company number: ${a.operator_register}`)] : []),
    // No full stop: it would become part of the address.
    a.operator_contact ? `Contact: ${a.operator_contact}` : "The operator has not entered a contact yet.",
  ];
}

/** Never says that a company is certified: the program cannot know it (ADR 039). */
function outsideTheEu(a: About): string {
  const google = and([...only(a.google_enabled, "sign-in"), ...only(a.push_enabled, "notifications")]);
  return and([
    ...only(a.behind_cloudflare, "Cloudflare"),
    ...only(google !== "", `Google (${google})`),
    ...only(a.push_enabled, "Mozilla, Apple or Microsoft (notifications, depending on your browser)"),
    ...only(a.ai_enabled, "Anthropic (reading receipts, meal ideas)"),
    "Splitwise (when you import from there)",
  ]);
}

export function privacy(a: About): Section[] {
  return [
    {
      title: "Who runs this server",
      text: [
        ...operator(a),
        "Sharelo is free. This page describes what the program does with your data. Ask the operator if something is unclear, or if you want something corrected or deleted that you cannot change yourself.",
      ],
    },
    {
      title: "What is stored",
      list: [
        "Your account: email address, name, a scrambled form of your password that cannot be turned back, whether you sign in with Google, your settings, when you signed up and last signed in, and where you are signed in now.",
        "Your groups: their names, the names in them, expenses, who paid and who owes what, payments between people, notes, categories, recurring payments, budgets and trips.",
        "Shopping lists of your groups: products, amounts, notes, when something was added and bought, and the section of the shop a product belongs to. The app does not store who added or ticked something.",
        "What you have at home, if your group uses the pantry: products, amounts, the place, the dates you enter, when a product came in, was opened, confirmed and used up. Also what your group said about a product: whether it is food, where you keep it and whether you always want it. Not who entered it.",
        ...only(
          a.ai_enabled,
          "What was read from a receipt: its products and its total, a check number of the photo, and the names your group corrected. When you agreed that Claude is used, and when you took it back. For the costs: when your account asked and what it cost, not what was asked.",
        ),
        ...only(
          a.ai_enabled,
          "For meal ideas: what your group never uses, its diet and what it does not like, what somebody chose on the page for meals, the ideas that were shown, favourites, when a meal was cooked, and the plan for the week. Everybody in the group sees all of it, and nobody else. Not who entered it.",
        ),
        "Receipts you add. The place a photo was taken at and other hidden details are removed. A PDF is kept as it is.",
        "Bank rows you import: date, amount, description and the other columns of the line. Only you see them until you turn them into an expense. The way you told Sharelo to read your bank's files, your shop rules, the shops it learned, and your own names and account numbers if you entered them.",
        "Payment details, if you enter them: your PayPal, Revolut or Wise name and your IBAN. Only somebody who owes you money in a group sees them.",
        "Devices that get notifications, and which reminders were already sent.",
        "Whom you matched to a Splitwise person in an import.",
      ],
    },
    {
      title: "Why the data is used, and on what basis",
      list: [
        "To give you the service: your account, groups, expenses, receipts, imports, payment details, and the mails that belong to them. Basis: the agreement with you, which is the terms (GDPR, Article 6(1)(b)).",
        "To keep the accounts of a group right, also for people in it who have no account. Basis: the interest of the group in knowing who owes what (Article 6(1)(f)).",
        "To keep the server safe and working: limits on sign-in, mails and storage, the operator's overview, blocking, backups. Basis: the interest of the operator and of everybody here in a service that works (Article 6(1)(f)).",
        ...only(a.google_enabled, "To offer sign-in with Google, the sign-in page loads Google's button. Basis: the interest in an easy sign-in (Article 6(1)(f))."),
        ...only(a.demo_enabled, "To let people try Sharelo without an account. Basis: the interest in showing what it does (Article 6(1)(f))."),
        ...only(a.push_enabled, "To send notifications to your device. Basis: your consent (Article 6(1)(a)). You take it back by switching them off in Settings. What was sent before stays lawful."),
        ...only(a.ai_enabled, "To read a receipt when you press the button. Basis: your consent (Article 6(1)(a)). You take it back under Account. What was sent before stays lawful."),
        ...only(
          a.ai_enabled,
          "To suggest meals when somebody in your group presses the button. Basis: the consent of the person who presses it (Article 6(1)(a)). Food rules can say something about health or beliefs, so for them the basis is the explicit consent of the person they are about (Article 9(2)(a)): whoever adds a rule about themselves reads next to the field that it is sent, and takes it back by removing it. Add something about another person only if they agree, and do not write whose rule it is.",
        ),
      ],
      text: [
        "An account needs an email address, a name and a way to sign in. Everything else is up to you: without it, only that function is missing. No computer makes decisions about you with legal or similarly serious consequences.",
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
        a.hosting ? sentence(`The server and its disk: ${a.hosting}`) : "The operator has not entered yet where the server stands.",
        ...only(a.email_enabled, "Brevo sends the mails. It gets your address and the text of each mail."),
        ...only(
          a.push_enabled,
          "Notifications go through the service of your browser: Google, Mozilla, Apple or Microsoft. They know the device. The text, which can hold names and amounts, is encrypted on the way and only your device can read it.",
        ),
        ...only(a.google_enabled, "Google: the sign-in page loads Google's button. If you use it, Google tells us your address and name, and knows that you signed in here."),
        ...only(
          a.ai_enabled,
          "Anthropic gets, when somebody who agreed presses the button: the photo of a receipt, with everything printed on it, and the product names of the group. Or for meal ideas the products the group has at home with amounts and dates, its basics and food rules, the choices on the page, titles of meals it did not want, and the language of the browser. Its service Claude reads the products or suggests the meals. Anthropic does not train its models with it and deletes it within 30 days; what the law requires or what looks like misuse can be kept longer, for up to 2 years.",
        ),
        "Splitwise, only when you import with a key: the server asks Splitwise with your key. The key is not stored.",
        "Exchange rates come from the European Central Bank and from the public list currency-api (at jsDelivr or Cloudflare Pages). The server asks for days and currencies, and nothing about you.",
        "A monitoring service may be told that a nightly job ran, with counts such as how many recurring expenses were made. No names, no amounts.",
        "PayPal opens in your browser only when you press its button on the Pay page. The link holds the other person's PayPal name and the amount.",
      ],
      text: ["Nothing is sold, and nothing is given to anybody else. There are no ads, no tracking and no statistics service."],
    },
    {
      title: "Services outside the EU",
      text: [
        `Some of these services belong to companies in the United States or can handle data there: ${outsideTheEu(a)}.`,
        "For companies on the list of the EU-US Data Privacy Framework, the European Commission has decided that the protection is adequate (GDPR, Article 45). For others another safeguard is needed, usually the Commission's standard contract clauses (Article 46). Ask the operator which one applies to a service, and for a copy.",
      ],
    },
    {
      title: "People without an account",
      text: [
        "Members of a group can type the name of somebody who has no account, and expenses, payments and notes about them. An import from Splitwise or from a bank can bring such names too. The data comes from these members, not from the person.",
        "Everybody in the group sees it. It is stored as long as the group.",
        "If this is about you: anybody in the group can correct an expense. Your name can be corrected or replaced by the operator. Write to the contact at the top, and say which group it is and how you are called there. You have the same rights as people with an account.",
      ],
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
        "Your account, settings, payment details and devices: until you remove them or delete the account.",
        "Bank rows you imported: as long as the group they were imported into.",
        "Expenses, payments and groups: as long as the group exists. A group is deleted only together with the account of the person who is alone in it. A deleted expense is hidden, but stays in the database for just as long.",
        `A deleted receipt: ${days(a.receipt_days)}, then the file is erased.`,
        ...only(a.ai_enabled, `What was read from a receipt: ${days(a.ai_lines_days)}. That the photo was read, and the corrected names, as long as the group. Food rules, meal ideas and the plan: as long as the group; a rule you remove is not sent any more. The record of costs: 400 days.`),
        "For limits on sign-in and mails: a scrambled form of the address and your network address, for up to about a day.",
        "An account that was never confirmed and never used is deleted after 30 days. A mail comes 8 days before.",
        `Backups: ${days(a.backup_days)} on the server${a.backup_remote_days === null ? ". They do not leave it" : `, and ${days(a.backup_remote_days)} in a second place`}. Whatever you delete is still in the backups for that long.`,
      ],
    },
    {
      title: "Taking your data with you, and deleting it",
      text: [
        "Under Account you can download your data, and delete your account at any time. The file holds your account and settings, your payment details and bank formats, and for each of your groups the names in it, the expenses, payments and recurring payments that involve you with their receipts, and the budgets and trip dates.",
        "The file does not hold waiting bank rows, shop rules, whom you matched in a Splitwise import, and your devices. The operator gives them to you when you ask.",
        "Deleting removes your address, password, payment details, devices and settings, and every group that only you are in, with its receipts. In groups you share, your name and the expenses stay, because the balances of the others depend on them. They are no longer connected to an account. Bank rows you imported into a shared group stay in the database, where no member of the group sees them.",
        `After that, backups still hold the old data for up to ${days(Math.max(a.backup_days, a.backup_remote_days ?? 0))}.`,
      ],
    },
    {
      title: "Your rights",
      list: [
        "See what is stored about you, and get a copy. Most of it is in the download under Account.",
        "Correct it: email, password and payment details under Account, expenses in the group. For your name, ask the operator.",
        "Delete it: under Account, or ask the operator.",
        "Have its use limited, for example while a mistake is being checked.",
        "Take it along: the download is a file that other programs can read.",
      ],
      text: [
        "For all of this you can write to the contact at the top. It costs nothing, and you get an answer within one month. If a request is difficult, it can take up to two months more, and you are told so within the first month.",
        "You can also complain to a data protection authority, in particular where you live, where you work, or where you think the rules were broken.",
      ],
    },
    {
      title: "Your right to object",
      text: [
        "Where the basis is an interest (Article 6(1)(f)), you can object at any time for reasons of your own situation. The operator then stops using the data, unless there are compelling reasons that weigh more than yours, or it is needed for a legal claim. Sharelo sends no advertising.",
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
        "Sharelo is a free service to write down shared expenses. This is who runs it.",
        ...operator(a),
        "Sharelo does not move money and is not a bank. Balances are only as right as what people enter. It is no financial or tax advice.",
      ],
    },
    {
      title: "No guarantee",
      text: [
        "The service comes as it is. It can have errors, be unavailable, lose data or end. The operator tries to announce an end in time, so that you can download your data.",
        "Keep your own copy of what matters to you. Under Account you can download your data.",
      ],
    },
    {
      title: "What you agree to",
      list: [
        "You are at least 16 years old if you create an account.",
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
