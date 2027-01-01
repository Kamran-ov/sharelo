import { ApiError } from "../api";
import {
  accountOptions,
  balanceNumbers,
  balanceStatusLabel,
  canStart,
  choiceValue,
  defaultPeople,
  explainLines,
  fromSelect,
  isRemembered,
  importFailureText,
  keyHeaders,
  LOST_ANSWER,
  loadStatsQueue,
  retryText,
  splitwiseErrorText,
  type BalanceLine,
  type ExplainRow,
  type Person,
  type Remembered,
  type StatsState,
} from "./splitwiseApi";

const person = (sw_user_id: number, name: string, is_me = false): Person => ({ sw_user_id, name, has_amounts: true, is_me });

describe("defaultPeople", () => {
  it("maps the key's owner to me and everyone else to a new person in a new group", () => {
    expect(defaultPeople([person(1, "Ann Rossi", true), person(2, "Bea Bianchi")], [], null)).toEqual({ "1": "me", "2": "new" });
  });

  it("pre-selects an existing member matching exactly on full or first name", () => {
    const members = [
      { id: 10, display_name: "Ann" },
      { id: 11, display_name: "bea" },
      { id: 12, display_name: "Carl Verdi" },
    ];
    const out = defaultPeople([person(1, "Ann Rossi", true), person(2, "Bea Bianchi"), person(3, "Carl Verdi")], members, 10);
    expect(out).toEqual({ "1": "me", "2": 11, "3": 12 });
  });

  it("never guesses between two members with the same name, nor picks my own member", () => {
    const members = [
      { id: 10, display_name: "Ann" },
      { id: 11, display_name: "Luca" },
      { id: 12, display_name: "luca" },
    ];
    expect(defaultPeople([person(2, "Luca Verdi"), person(3, "Ann Bianchi")], members, 10)).toEqual({ "2": "new", "3": "new" });
  });
});

describe("remembered matches (050)", () => {
  const remembered = (sw: number, r: Partial<Remembered>): Remembered => ({ splitwise_user_id: sw, member_id: null, profile_id: null, new: false, ...r });

  it("pre-selects a remembered member, account or new person", () => {
    const memory = [remembered(2, { profile_id: 40 }), remembered(3, { member_id: 12 }), remembered(4, { new: true })];
    const out = defaultPeople([person(1, "Ann Rossi", true), person(2, "Bea Bianchi"), person(3, "Carl"), person(4, "Dora")], [], null, memory);
    expect(out).toEqual({ "1": "me", "2": { profile: 40 }, "3": 12, "4": "new" });
  });

  it("a remembered match beats the name rule, and the key's owner is always me", () => {
    const members = [
      { id: 10, display_name: "Ann" },
      { id: 11, display_name: "Bea" },
    ];
    const memory = [remembered(1, { member_id: 11 }), remembered(2, { new: true })];
    expect(defaultPeople([person(1, "Ann Rossi", true), person(2, "Bea Bianchi")], members, 10, memory)).toEqual({ "1": "me", "2": "new" });
  });

  it("never pre-selects an account from a name alone", () => {
    expect(defaultPeople([person(2, "Bea Bianchi")], [], null, [])).toEqual({ "2": "new" });
  });

  it("marks only a choice that still equals the remembered one", () => {
    const memory = [remembered(2, { profile_id: 40 })];
    expect(isRemembered(2, { profile: 40 }, memory)).toBe(true);
    expect(isRemembered(2, "new", memory)).toBe(false);
    expect(isRemembered(3, "new", memory)).toBe(false);
  });

  it("offers an account already in the group only as its member", () => {
    const accounts = [
      { profile_id: 40, display_name: "Bea", via_group: "Home" },
      { profile_id: 41, display_name: "Cy", via_group: "Home" },
    ];
    expect(accountOptions(accounts, [{ id: 11, display_name: "Bea", profile_id: 40 }]).map((a) => a.profile_id)).toEqual([41]);
  });

  it("round-trips an account through the select value and sends {profile: id}", () => {
    expect(choiceValue({ profile: 40 })).toBe("p:40");
    expect(fromSelect("p:40")).toEqual({ profile: 40 });
    expect(fromSelect("12")).toBe(12);
    expect(fromSelect("me")).toBe("me");
  });
});

describe("canStart", () => {
  it("needs a ticked group with a usable target", () => {
    expect(canStart([], {})).toBe(false);
    expect(canStart([1], { 1: { kind: "new", name: " ", currency: "EUR" } })).toBe(false);
    expect(canStart([1], { 1: { kind: "new", name: "Casa", currency: "eu" } })).toBe(false);
    expect(canStart([1], { 1: { kind: "existing", groupId: null } })).toBe(false);
  });

  it("starts when every ticked group has a name+currency or a chosen group", () => {
    expect(canStart([1, 2], { 1: { kind: "new", name: "Casa", currency: "EUR" }, 2: { kind: "existing", groupId: 7 } })).toBe(true);
  });
});

describe("retryText", () => {
  it("says seconds, minutes, or a few minutes when Splitwise gave no time", () => {
    expect(retryText(1)).toBe("in 1 second");
    expect(retryText(30)).toBe("in 30 seconds");
    expect(retryText(90)).toBe("in 2 minutes");
    expect(retryText(null)).toBe("in a few minutes");
  });
});

describe("splitwiseErrorText", () => {
  it("explains a wrong key and a rate limit with its retry time", () => {
    expect(splitwiseErrorText(new ApiError(400, "splitwise_key_invalid", "x"))).toMatch(/did not accept this key/);
    expect(splitwiseErrorText(new ApiError(429, "splitwise_rate_limited", "x", { retry_after_seconds: 60 }))).toBe(
      "Splitwise is limiting requests. Try again in 1 minute.",
    );
  });

  it("says Splitwise refused a 403 without depending on the server detail", () => {
    expect(splitwiseErrorText(new ApiError(502, "splitwise_forbidden", "x"))).toBe(
      "Splitwise refused the request (403). Try again later.",
    );
  });
});

describe("importFailureText", () => {
  it("importFailureText_says_import_may_have_finished_on_524_and_network_error", () => {
    for (const e of [new ApiError(524, "network", "A timeout occurred"), new ApiError(0, "network", "Cannot reach the server"), new TypeError("x")]) {
      expect(importFailureText(e)).toEqual({ text: LOST_ANSWER, maybeDone: true });
    }
  });

  it("importFailureText_shows_the_server_reason_for_a_json_refusal", () => {
    const e = new ApiError(400, "balance_mismatch", "balance_mismatch: Balances differ for Ann");
    expect(importFailureText(e)).toEqual({ text: "balance_mismatch: Balances differ for Ann", maybeDone: false });
  });
});

describe("loadStatsQueue", () => {
  const stats = (id: number) => ({ id, expenses: id, payments: 0, deleted: 0, first_date: null, last_date: null, currencies: {}, suggested_currency: "EUR", people: [] });

  it("stats_fill_every_card_in_order", async () => {
    const order: number[] = [];
    let inFlight = 0;
    const seen: Array<[number, StatsState["state"]]> = [];
    await loadStatsQueue(
      [3, 1, 2],
      async (id) => {
        inFlight += 1;
        expect(inFlight).toBe(1); // one request at a time
        order.push(id);
        await Promise.resolve();
        inFlight -= 1;
        return stats(id);
      },
      (id, s) => seen.push([id, s.state]),
    );
    expect(order).toEqual([3, 1, 2]);
    expect(seen).toEqual([
      [3, "ok"],
      [1, "ok"],
      [2, "ok"],
    ]);
  });

  it("stats_rate_limit_marks_only_that_card", async () => {
    const seen: Record<number, StatsState> = {};
    await loadStatsQueue(
      [1, 2, 3],
      async (id) => {
        if (id === 2) throw new ApiError(429, "splitwise_rate_limited", "x", { retry_after_seconds: 30 });
        return stats(id);
      },
      (id, s) => {
        seen[id] = s;
      },
    );
    expect(seen[1].state).toBe("ok");
    expect(seen[2]).toEqual({ state: "error", text: "Splitwise is limiting requests. Try again in 30 seconds." });
    expect(seen[3].state).toBe("ok");
  });
});

it("sends the key trimmed, in the header only", () => {
  expect(keyHeaders("  abc  ")).toEqual({ "X-Splitwise-Key": "abc" });
});

describe("balanceStatusLabel", () => {
  it("marks both kinds of equal with a tick and a difference with a cross", () => {
    expect(balanceStatusLabel("ok")).toBe("✓ Equal");
    expect(balanceStatusLabel("ok_adjusted")).toBe("✓ Equal after a 1-cent rounding fix");
    expect(balanceStatusLabel("diff")).toBe("✗ Differs");
  });

  it("leaves a currency that is not compared without tick or cross", () => {
    expect(balanceStatusLabel("not_compared")).toBe("Other currency, not compared");
  });
});

describe("explainLines", () => {
  const conversion: ExplainRow = {
    sw_id: 9103,
    date: "2026-03-12",
    description: "Converted",
    currency_code: "EUR",
    cost_cents: 620,
    own_cents: -620,
    x_cents: null,
    why: "conversion",
    held_by: null,
  };
  const heldElsewhere: ExplainRow = {
    sw_id: 9104,
    date: "2026-03-13",
    description: "Taxi Varna",
    currency_code: "BGN",
    cost_cents: 600,
    own_cents: 300,
    x_cents: 300,
    why: "held_elsewhere",
    held_by: { group_id: 4, name: "Rome" },
  };
  const line = (explain: BalanceLine["explain"]): BalanceLine => ({
    name: "Ann",
    currency: "BGN",
    splitwise_cents: 0,
    ours_cents: -620,
    ours_currency: "EUR",
    status: "not_compared",
    explain,
  });
  const k3 = { shown_diff_cents: -620, in_currency_cents: 1213, rates_cents: 0, unexplained_cents: 1213, rows: [conversion] };

  it("lists conversions with their own currency after the unexplained part, then the rates line", () => {
    expect(explainLines(line(k3)).map((l) => l.text)).toEqual([
      "In BGN: Splitwise +12.13 more than the BGN expenses imported",
      "Not in any BGN expense: +12.13 BGN",
      "Splitwise currency conversions on this group:",
      "Converted: −6.20 EUR, 12 Mar · amount in BGN not given by Splitwise",
      "Rates and rounding: 0.00 EUR",
    ]);
  });

  it("lists rows not imported with their amount in the line's currency and names only my group", () => {
    const explain = { ...k3, unexplained_cents: 913, rows: [conversion, heldElsewhere] };
    const texts = explainLines(line(explain)).map((l) => l.text);
    expect(texts).toContain("Taxi Varna: +3.00 BGN, 13 Mar · not imported: held by Rome");
    expect(texts).toContain("Not in any BGN expense: +9.13 BGN");
    const someoneElses = { ...explain, rows: [{ ...heldElsewhere, held_by: null }] };
    expect(explainLines(line(someoneElses)).map((l) => l.text)).toContain(
      "Taxi Varna: +3.00 BGN, 13 Mar · not imported: held by another Sharelo group",
    );
  });

  it("shows the unexplained line only when it is not zero", () => {
    const rates = { shown_diff_cents: 109, in_currency_cents: 0, rates_cents: 109, unexplained_cents: 0, rows: [] };
    expect(explainLines(line(rates)).map((l) => l.text)).toEqual([
      "In BGN: Splitwise the same as the BGN expenses imported",
      "Rates and rounding: +1.09 EUR",
    ]);
    expect(explainLines(line(rates)).some((l) => l.kind === "unexplained")).toBe(false);
  });

  it("is empty for a line without an explanation", () => {
    expect(explainLines(line(null))).toEqual([]);
  });

  it("gives both preview numbers their currency", () => {
    expect(balanceNumbers(line(k3))).toBe("Splitwise 0.00 BGN · after import −6.20 EUR");
  });
});
