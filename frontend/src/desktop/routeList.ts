// Ticket 055 §1: every route of `App.tsx`, with what a 1440 px screen must show for it. The e2e
// `desktop-routes.spec.ts` opens each one; `routeList.test.ts` fails when `App.tsx` gains a path
// that is not listed here, so no route can fall back to the phone page on desktop unnoticed.

export interface DesktopRoute {
  /** The `path` exactly as written in App.tsx (nested ones relative, "" for an index route). */
  path: string;
  /** "screen": shows `[data-desktop-screen=<screen>]`; "redirect": lands on `lands` (a RegExp source). */
  kind: "screen" | "redirect";
  screen?: string;
  lands?: string;
  /** "public" routes are opened signed out; the rest as the fixture user. */
  auth: "public" | "signed-in";
  /** A URL to open in the e2e fixture (`e2e_reset`: Home = group 1, Rome trip token). */
  url: string;
  /** Screenshot file stem in docs/screenshots/055/. */
  shot?: string;
}

export const E2E_HOME = 1;
export const E2E_ROME_TOKEN = "e2e-rome-token";

export const DESKTOP_ROUTES: DesktopRoute[] = [
  { path: "/login", kind: "screen", screen: "auth", auth: "public", url: "/login", shot: "login" },
  { path: "/join/:token", kind: "screen", screen: "auth", auth: "public", url: `/join/${E2E_ROME_TOKEN}`, shot: "join" },
  { path: "/forgot", kind: "screen", screen: "auth", auth: "public", url: "/forgot", shot: "forgot" },
  { path: "/reset/:uid/:token", kind: "screen", screen: "auth", auth: "public", url: "/reset/x/y", shot: "reset" },
  { path: "/verify/:token", kind: "screen", screen: "auth", auth: "public", url: "/verify/x", shot: "verify" },
  { path: "/confirm-email/:token", kind: "screen", screen: "auth", auth: "public", url: "/confirm-email/x", shot: "confirm-email" },
  { path: "/sign-up/:token", kind: "screen", screen: "auth", auth: "public", url: "/sign-up/x", shot: "sign-up" },
  // 084: one column of text in both layouts.
  { path: "/privacy", kind: "screen", screen: "legal", auth: "public", url: "/privacy" },
  { path: "/terms", kind: "screen", screen: "legal", auth: "public", url: "/terms" },
  { path: "/groups", kind: "screen", screen: "groups", auth: "signed-in", url: "/groups", shot: "groups" },
  { path: "/trips", kind: "screen", screen: "trip-compare", auth: "signed-in", url: "/trips" },
  // 069: the home-screen shortcut; the shell then opens its add panel.
  { path: "/add", kind: "redirect", lands: `/g/${E2E_HOME}/expenses$`, auth: "signed-in", url: "/add" },
  // 058: the app's Settings and Import; the account and the old Splitwise URLs redirect into them.
  { path: "/account", kind: "redirect", lands: "/settings\\?section=account$", auth: "signed-in", url: "/account" },
  { path: "/settings", kind: "screen", screen: "settings", auth: "signed-in", url: "/settings", shot: "app-settings" },
  { path: "/settings/categories", kind: "redirect", lands: "/settings\\?section=categories$", auth: "signed-in", url: "/settings/categories" },
  // 060: bank formats are the person's own, in the app's Settings.
  { path: "/settings/bank-formats", kind: "redirect", lands: "/settings\\?section=bank-formats$", auth: "signed-in", url: "/settings/bank-formats" },
  { path: "/settings/bank-formats/new", kind: "screen", screen: "bank-format-editor", auth: "signed-in", url: "/settings/bank-formats/new", shot: "bank-format-new" },
  { path: "/settings/bank-formats/:fid", kind: "redirect", lands: "/settings\\?section=bank-formats$", auth: "signed-in", url: "/settings/bank-formats/999999" },
  { path: "/import", kind: "screen", screen: "import", auth: "signed-in", url: "/import?source=splitwise-api", shot: "import" },
  { path: "/import/splitwise", kind: "redirect", lands: "/import\\?source=splitwise-api$", auth: "signed-in", url: "/import/splitwise" },
  { path: "/g/:id", kind: "redirect", lands: `/g/${E2E_HOME}/expenses$`, auth: "signed-in", url: `/g/${E2E_HOME}` },
  { path: "expenses", kind: "screen", screen: "expenses", auth: "signed-in", url: `/g/${E2E_HOME}/expenses`, shot: "expenses" },
  // 093: the fixture's Home has the switch off; the screen itself: desktop-shopping.spec.ts.
  { path: "shopping", kind: "redirect", lands: `/g/${E2E_HOME}/expenses$`, auth: "signed-in", url: `/g/${E2E_HOME}/shopping` },
  // 096: the same; the screen: desktop-meals.spec.ts.
  { path: "meals", kind: "redirect", lands: `/g/${E2E_HOME}/expenses$`, auth: "signed-in", url: `/g/${E2E_HOME}/meals` },
  // 094: the same; the screen: desktop-pantry.spec.ts.
  { path: "pantry", kind: "redirect", lands: `/g/${E2E_HOME}/expenses$`, auth: "signed-in", url: `/g/${E2E_HOME}/pantry` },
  { path: "bank-import", kind: "screen", screen: "bank-import", auth: "signed-in", url: `/g/${E2E_HOME}/bank-import`, shot: "bank-import" },
  { path: "balances", kind: "screen", screen: "balances", auth: "signed-in", url: `/g/${E2E_HOME}/balances`, shot: "balances" },
  { path: "insights", kind: "screen", screen: "insights", auth: "signed-in", url: `/g/${E2E_HOME}/insights`, shot: "insights" },
  { path: "insights/year", kind: "screen", screen: "year-review", auth: "signed-in", url: `/g/${E2E_HOME}/insights/year?scope=home`, shot: "year-review" },
  {
    path: "insights/category/:cat",
    kind: "redirect",
    lands: `/g/${E2E_HOME}/insights\\?view=month&period=2026-11&.*panel=category%3A1%3A%3Alines`,
    auth: "signed-in",
    url: `/g/${E2E_HOME}/insights/category/1?view=month&period=2026-11`,
  },
  {
    path: "insights/trip/:trip",
    kind: "redirect",
    lands: `/g/${E2E_HOME}/insights\\?view=year&period=2026&.*panel=trip%3A2%3A2026-01-01%3A2026-12-31`,
    auth: "signed-in",
    url: `/g/${E2E_HOME}/insights/trip/2?view=year&period=2026`,
  },
  // The frame is there for any group; this one is no trip, so it shows the refusal with Retry (082).
  { path: "trip", kind: "screen", screen: "trip-summary", auth: "signed-in", url: `/g/${E2E_HOME}/trip` },
  { path: "recurring", kind: "screen", screen: "recurring", auth: "signed-in", url: `/g/${E2E_HOME}/recurring`, shot: "recurring" },
  { path: "settings", kind: "screen", screen: "settings", auth: "signed-in", url: `/g/${E2E_HOME}/settings`, shot: "settings" },
  { path: "splitwise-import", kind: "redirect", lands: `/import\\?source=splitwise-csv&group=${E2E_HOME}$`, auth: "signed-in", url: `/g/${E2E_HOME}/splitwise-import` },
  { path: "", kind: "redirect", lands: `/g/${E2E_HOME}/expenses$`, auth: "signed-in", url: `/g/${E2E_HOME}/` },
  { path: "*", kind: "redirect", lands: "/groups$", auth: "signed-in", url: "/no-such-page" },
];

/** Every `path` written in App.tsx source ("" for an `index` route). */
export function appPaths(source: string): string[] {
  const paths = [...source.matchAll(/<Route\b[^>]*?\bpath="([^"]*)"/g)].map((m) => m[1]);
  const indexes = [...source.matchAll(/<Route\b[^>]*?\bindex\b/g)].map(() => "");
  return [...paths, ...indexes];
}
