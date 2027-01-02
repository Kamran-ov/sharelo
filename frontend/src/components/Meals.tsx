import { useEffect, useState, type ReactNode } from "react";
import { Link, Navigate, useOutletContext } from "react-router-dom";

import type { GroupDetail } from "../api";
import { useMe } from "../auth";
import { useIsDesktop } from "../desktop/useIsDesktop";
import { RULES_ARE_SENT } from "../lib/aiConsent";
import { shortDay } from "../lib/dates";
import {
  BUY,
  choicesText,
  cookedBody,
  dayText,
  isMissing,
  lackText,
  leftOutText,
  MEALS,
  MINUTES,
  minutesText,
  PEOPLE_MAX,
  planDays,
  reason,
  storedChoices,
  toBuy,
  usedLines,
  type Choices,
  type Meal,
  type MealsData,
  type RuleKind,
  type UsedLine,
} from "../lib/meals";
import { amountText, TYPED_UNITS, type TypedUnit } from "../lib/shopping";
import { mealsPath, useMeals, type MealsPage as Page } from "../pages/useMeals";
import { useShopping, type Shopping } from "../pages/useShopping";
import { LastKnown, useNeedsInternet } from "./Offline";
import { ListSwitch } from "./ProductParts";
import { Agree, FullPage } from "./ReadReceipt";
import Toast from "./Toast";
import { Button, Card, Chip, ErrorText, Field, INPUT, List, LoadFailure, LoadingBlock, Segmented } from "./ui";
import { useToday } from "./useToday";
import { Frame } from "./Waiting";

/** Ticket 096: meals from what is at home, the same in both layouts. */

/** Nothing on this page may say whether something can still be eaten (`meals.test.tsx` reads its words). */
const CHECK = "Made by a computer. Check the steps, and look at each product before you use it.";
const NO_GUARANTEE = "This is a help and not a guarantee for allergies. Always check the label.";

export default function MealsPage() {
  const group = useOutletContext<GroupDetail>();
  if (!group.pantry_on) return <Navigate to={`/g/${group.id}/expenses`} replace />;
  return <Meals group={group} />;
}

interface Shared {
  m: Page;
  s: Shopping;
  today: string;
  offline: string | null;
}

function Meals({ group }: { group: GroupDetail }) {
  const desktop = useIsDesktop();
  const m = useMeals(group);
  const s = useShopping(group);
  const today = useToday();
  const offline = useNeedsInternet();
  const [rules, setRules] = useState(false);
  const [cooking, setCooking] = useState<Meal | null>(null);
  const [unwanted, setUnwanted] = useState<Meal | null>(null);
  const shared: Shared = { m, s, today, offline };
  const card = (meal: Meal, key: string = meal.uid, extra?: ReactNode) => <MealCard key={key} meal={meal} {...shared} extra={extra} onCook={() => setCooking(meal)} onNotThis={() => setUnwanted(meal)} />;
  const grid = desktop ? "grid grid-cols-2 items-start gap-4" : "space-y-3";
  return (
    <section data-desktop-screen={desktop ? "meals" : undefined} aria-label="Meals" className={desktop ? "space-y-6 pb-6" : "space-y-5 px-5 pb-28"}>
      {!desktop && <ListSwitch groupId={group.id} here="pantry" />}
      <div className="flex items-center justify-between gap-3">
        <h2 className="font-heading text-xl font-semibold">What can we cook?</h2>
        <Link to={`/g/${group.id}/pantry`} className="shrink-0 py-2 text-sm font-semibold text-primary">
          Pantry
        </Link>
      </div>
      <LastKnown reads={[mealsPath(group.id)]} groupId={group.id} expenses={false} />
      {!m.data ? (
        m.meals.isError ? (
          <LoadFailure label="the meals" error={m.meals.error} retrying={m.meals.isFetching} onRetry={() => void m.meals.refetch()} />
        ) : (
          <LoadingBlock label="the meals" />
        )
      ) : (
        <>
          <CookNow data={m.data} card={card} grid={grid} />
          <Ask group={group} data={m.data} {...shared} />
          {m.error && <ErrorText>{m.error.text}</ErrorText>}
          {s.error && <ErrorText>{s.error}</ErrorText>}
          <Result data={m.data} asking={m.asking} card={card} grid={grid} />
          <Plan data={m.data} {...shared} card={card} grid={grid} />
          <OtherFavourites data={m.data} card={card} grid={grid} />
          <Button className={desktop ? "" : "w-full"} onClick={() => setRules(true)}>
            Food rules and basics
          </Button>
        </>
      )}
      {rules && m.data && <Rules data={m.data} {...shared} onClose={() => setRules(false)} />}
      {cooking && <CookedSheet meal={cooking} {...shared} onClose={() => setCooking(null)} />}
      {unwanted ? (
        <Toast
          key={unwanted.uid}
          message={`${unwanted.title} is not suggested for 30 days`}
          onUndo={() => {
            void m.notThis(unwanted.uid, false);
            setUnwanted(null);
          }}
          onDone={() => setUnwanted(null)}
        />
      ) : (
        s.notice && <Toast key={s.notice.n} message={s.notice.message} onUndo={s.notice.undo} action={s.notice.action} onDone={s.clearNotice} />
      )}
    </section>
  );
}

const Title = ({ children }: { children: ReactNode }) => <h3 className="px-1 font-heading text-md font-semibold">{children}</h3>;
type Card = (meal: Meal, key?: string, extra?: ReactNode) => ReactNode;
interface Part {
  data: MealsData;
  card: Card;
  grid: string;
}

// ---- favourites ----

function CookNow({ data, card, grid }: Part) {
  const now = data.favourites.filter((f) => f.can_cook);
  if (now.length === 0) return null; // load-state: `data` is loaded
  return (
    <section aria-label="You can cook these now" className="space-y-2" data-testid="cook-now">
      <Title>You can cook these now</Title>
      <div className={grid}>{now.map((f) => card(f, `now ${f.uid}`))}</div>
    </section>
  );
}

function OtherFavourites({ data, card, grid }: Part) {
  const later = data.favourites.filter((f) => !f.can_cook);
  if (later.length === 0) return null; // load-state: `data` is loaded
  return (
    <section aria-label="Other favourites" className="space-y-2" data-testid="other-favourites">
      <Title>Other favourites</Title>
      <div className={grid}>{later.map((f) => card(f, `later ${f.uid}`))}</div>
    </section>
  );
}

// ---- asking ----

function Ask({ group, data, m, offline }: Shared & { group: GroupDetail; data: MealsData }) {
  const { data: me } = useMe();
  const desktop = useIsDesktop();
  const [choices, setChoices] = useState<Choices>(() => storedChoices(group.id));
  const [agreeing, setAgreeing] = useState(false);
  const refused = m.error?.code === "ai_consent_needed"; // the words changed, or it was taken back elsewhere
  const { clearError } = m;
  useEffect(() => {
    if (!refused) return;
    setAgreeing(true);
    clearError();
  }, [refused, clearError]);
  if (!me?.ai) return null; // load-state: who cannot ask sees what the others asked
  const agreed = me.ai.agreed;
  const set = (patch: Partial<Choices>) => setChoices((now) => ({ ...now, ...patch }));
  const nothing = data.at_home === 0;
  const people = (by: number) => set({ people: Math.min(PEOPLE_MAX, Math.max(1, choices.people + by)) });
  return (
    <Card className="space-y-4 p-4" role="region" aria-label="Ask for ideas" data-testid="ask-meals">
      <div className="flex items-center justify-between gap-3" role="group" aria-label="For how many people">
        <span>For how many people</span>
        <span className="flex items-center gap-1">
          <Button aria-label="One person less" className="size-11 p-0" disabled={choices.people <= 1} onClick={() => people(-1)}>
            −
          </Button>
          <output className="w-10 text-center text-md font-semibold tabular-nums" data-testid="people">
            {choices.people}
          </output>
          <Button aria-label="One person more" className="size-11 p-0" disabled={choices.people >= PEOPLE_MAX} onClick={() => people(1)}>
            +
          </Button>
        </span>
      </div>
      <Segmented label="Which meal" columns={desktop ? 4 : 2} options={MEALS} value={choices.meal} onChange={(meal) => set({ meal })} />
      <Segmented label="How much time" options={MINUTES} value={choices.minutes ?? 0} onChange={(n) => set({ minutes: n === 0 ? null : n })} />
      <Segmented label="What may be missing" options={BUY} value={choices.buy} onChange={(buy) => set({ buy })} />
      {data.kept.length > 0 && <p className="text-sm text-muted">Kept for your plan: {data.kept.map((k) => (k.amount_milli === null ? k.name : `${k.name} (${amountText({ amount_milli: k.amount_milli, unit: k.unit })})`)).join(", ")}</p>}
      {data.past.length > 0 && <p className="text-sm text-muted">Not counted: {data.past.map((p) => `${p.name}, best before was ${shortDay(p.best_before)}`).join("; ")}</p>}
      {nothing && <p data-testid="nothing-at-home">{data.kept.length > 0 || data.past.length > 0 ? "Nothing is left to cook with. Finish a shopping, or type what you have." : "The pantry is empty. Finish a shopping, or type what you have."}</p>}
      {offline && <p className="text-sm text-muted">{offline}</p>}
      <Button variant="primary" className="w-full" disabled={nothing || m.asking || offline !== null} onClick={() => (agreed ? void m.ask(choices) : setAgreeing(true))}>
        {data.round ? "Ask for new ideas" : "Ask for ideas"}
      </Button>
      {agreeing && (
        <FullPage title="Meal ideas" onClose={() => setAgreeing(false)}>
          <Agree
            then="ask for ideas"
            onClose={() => setAgreeing(false)}
            onAgreed={() => {
              setAgreeing(false);
              void m.ask(choices);
            }}
          />
        </FullPage>
      )}
    </Card>
  );
}

function Result({ data, asking, card, grid }: Part & { asking: boolean }) {
  const round = data.round;
  const fit = round?.meals.filter((x) => !x.nearest) ?? [];
  const nearest = round?.meals.filter((x) => x.nearest) ?? [];
  const out = round ? leftOutText(round.left_out) : "";
  return (
    <div aria-live="polite" className="space-y-3">
      {asking && (
        <p className="animate-pulse py-6 text-center motion-reduce:animate-none" data-testid="asking">
          Looking for meals with what you have… This can take a minute.
        </p>
      )}
      {round && !asking && (
        <section aria-label="Ideas" className="space-y-3" data-testid="ideas">
          <div>
            <Title>Ideas</Title>
            <p className="px-1 text-sm text-muted">{choicesText(round)}</p>
          </div>
          {round.short && (
            <p className="px-1 font-semibold" data-testid="not-enough">
              There is not enough at home{fit.length > 0 ? " for more than this" : ""}.
            </p>
          )}
          <div className={grid}>{fit.map((x) => card(x))}</div>
          {nearest.length > 0 && (
            <div className="space-y-2" data-testid="nearest">
              <Title>The nearest idea</Title>
              {nearest.map((x) => card(x))}
            </div>
          )}
          {out && <p className="px-1 text-sm text-muted">{out}</p>}
        </section>
      )}
    </div>
  );
}

// ---- one meal ----

function MealCard({ meal, m, s, today, offline, extra, onCook, onNotThis }: Shared & { meal: Meal; extra?: ReactNode; onCook: () => void; onNotThis: () => void }) {
  const [open, setOpen] = useState(false);
  const [planning, setPlanning] = useState(false);
  const off = m.busy || offline !== null;
  const names = (result: string) => meal.ingredients.filter((i) => i.result === result).map((i) => i.name);
  const lacking = meal.ingredients.filter(isMissing);
  const buy = toBuy(meal, (s.lines ?? []).filter((l) => !l.ticked).map((l) => l.name));
  const action = (label: string, run: () => void, needsInternet = true) => (
    <Button className="text-sm" aria-label={`${meal.title}: ${label.toLowerCase()}`} disabled={needsInternet && off} onClick={run}>
      {label}
    </Button>
  );
  return (
    <Card className="min-w-0 space-y-3 p-4" role="article" aria-label={meal.title} data-testid="meal">
      <div className="space-y-1">
        <h4 className="break-words font-heading text-md font-semibold">{meal.title}</h4>
        <p className="text-sm text-muted">
          {minutesText(meal.minutes)} · for {meal.people}
          {meal.last_cooked_on && ` · cooked ${shortDay(meal.last_cooked_on)}`}
        </p>
        {meal.forbidden ? <p className="break-words text-sm font-semibold text-danger">Contains {meal.forbidden}, which you never use</p> : <p className="break-words text-sm font-semibold">{reason(meal, today)}</p>}
      </div>
      <dl className="space-y-1 text-sm">
        {names("home").length > 0 && <Products title="At home" text={[...new Set(names("home"))].join(", ")} />}
        {names("basic").length > 0 && <Products title="From your basics" text={names("basic").join(", ")} />}
        {lacking.length > 0 && <Products title="Missing" text={lacking.map((i) => `${i.name} (${lackText(i)})`).join(", ")} />}
      </dl>
      {open && (
        <div className="space-y-3 text-sm" data-testid="meal-steps">
          <p className="rounded-md bg-sunken p-3 text-muted">{CHECK}</p>
          <ul className="space-y-1">
            {meal.ingredients.map((i, n) => (
              <li key={n} className="flex justify-between gap-3">
                <span className="min-w-0 break-words">
                  {i.name}
                  {i.word.toLowerCase() !== i.name.toLowerCase() && <span className="text-muted"> · for: {i.word}</span>}
                </span>
                <span className="shrink-0 tabular-nums">{amountText(i)}</span>
              </li>
            ))}
          </ul>
          <ol className="list-decimal space-y-1 pl-5">
            {meal.steps.map((step, n) => (
              <li key={n} className="break-words">
                {step}
              </li>
            ))}
          </ol>
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        <Button className="text-sm" aria-expanded={open} aria-label={`${meal.title}: ${open ? "hide" : "show"} steps`} onClick={() => setOpen(!open)}>
          {open ? "Hide steps" : "Steps"}
        </Button>
        {lacking.length > 0 &&
          (buy.length > 0 || s.lines === null ? (
            action("Put them on the list", () => void s.addAll(buy), false)
          ) : (
            <span className="inline-flex min-h-11 items-center px-2 text-sm text-muted">On the list</span>
          ))}
        {action("We cooked this", onCook)}
        <Button className="text-sm" aria-pressed={meal.favourite} aria-label={`${meal.title}: favourite`} disabled={off} onClick={() => void m.favourite(meal.uid, !meal.favourite)}>
          {meal.favourite ? "★ Favourite" : "☆ Favourite"}
        </Button>
        {extra ?? (
          <>
            <Button className="text-sm" aria-expanded={planning} aria-label={`${meal.title}: plan it`} disabled={off} onClick={() => setPlanning(!planning)}>
              Plan it
            </Button>
            {!meal.favourite &&
              action("Not this", () => {
                void m.notThis(meal.uid, true).then((done) => done && onNotThis());
              })}
          </>
        )}
      </div>
      {planning && (
        <div role="group" aria-label={`A day for ${meal.title}`} className="flex flex-wrap gap-2">
          {planDays(today).map((day) => (
            <Chip
              key={day}
              disabled={off}
              onClick={() => {
                void m.plan(meal.uid, day).then((done) => done && setPlanning(false));
              }}
            >
              {dayText(day, today)}
            </Chip>
          ))}
        </div>
      )}
    </Card>
  );
}

const Products = ({ title, text }: { title: string; text: string }) => (
  <div className="break-words">
    <dt className="inline text-muted">{title}: </dt>
    <dd className="inline">{text}</dd>
  </div>
);

// ---- the plan ----

function Plan({ data, m, today, offline, card, grid }: Shared & Part) {
  if (data.plan.length === 0) return null; // load-state: `data` is loaded
  const over = data.plan.filter((p) => p.day < today);
  const next = data.plan.filter((p) => p.day >= today);
  const row = (p: MealsData["plan"][number]) => (
    <div key={p.uid} className="min-w-0 space-y-1" data-testid="planned">
      <p className="px-1 text-sm font-semibold text-muted">{dayText(p.day, today)}</p>
      {card(
        p.meal,
        p.uid,
        <Button className="text-sm" aria-label={`${p.meal.title}: take it off the plan`} disabled={m.busy || offline !== null} onClick={() => void m.unplan(p.uid)}>
          Remove from the plan
        </Button>,
      )}
    </div>
  );
  return (
    <section aria-label="Plan" className="space-y-3" data-testid="plan">
      {over.length > 0 && (
        <>
          <Title>Cooked?</Title>
          <div className={grid}>{over.map(row)}</div>
        </>
      )}
      {next.length > 0 && (
        <>
          <Title>Plan for the week</Title>
          <div className={grid}>{next.map(row)}</div>
        </>
      )}
    </section>
  );
}

// ---- "We cooked this" ----

const LEFT: { value: UsedLine["left"]; label: string }[] = [
  { value: "still", label: "Still there" },
  { value: "little", label: "Little left" },
  { value: "none", label: "Used up" },
];

function CookedSheet({ meal: opened, m, today, offline, onClose }: Shared & { meal: Meal; onClose: () => void }) {
  // As it was when the screen was opened: its number says which cooking this is (`lib/meals.ts:cookedBody`).
  const [meal, setMeal] = useState(opened);
  const [lines, setLines] = useState(() => usedLines(opened));
  const [done, setDone] = useState<{ already: boolean; now: Meal | undefined } | null>(null);
  const [wrong, setWrong] = useState("");
  const patch = (at: number, p: Partial<UsedLine>) => setLines((all) => all.map((l, n) => (n === at ? { ...l, ...p } : l)));
  const save = async () => {
    const body = cookedBody(meal, lines, today);
    if ("wrong" in body) return setWrong(`Enter an amount such as 2 or 1.5 for ${body.wrong}, or leave it empty.`);
    setWrong("");
    const answer = await m.cook(meal.uid, body);
    if (!answer) return;
    const { round, favourites, plan } = answer.meals;
    const now = [...(round?.meals ?? []), ...favourites, ...plan.map((p) => p.meal)].find((x) => x.uid === meal.uid);
    setDone({ already: answer.already, now });
  };
  if (done)
    return (
      <Frame title={meal.title} onClose={onClose}>
        <div className="space-y-4" data-testid="cooked-done">
          <p role="status">{done.already ? "Somebody has entered this already. Nothing was changed." : "Enjoy your meal. The pantry is up to date."}</p>
          {done.already && done.now && (
            <Button
              className="w-full"
              onClick={() => {
                setMeal(done.now!);
                setLines(usedLines(done.now!));
                setDone(null);
              }}
            >
              We cooked it again
            </Button>
          )}
          <Button variant="primary" className="w-full" onClick={onClose}>
            Done
          </Button>
        </div>
      </Frame>
    );
  return (
    <Frame title={`We cooked ${meal.title}`} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <p>{lines.length > 0 ? "What did you use? The pantry is changed when you save." : "Nothing of it is in the pantry, so nothing is changed there."}</p>
        {lines.map((l, n) => (
          <div key={l.use.name} className="space-y-1.5" data-testid="used-line">
            {l.amount === undefined ? (
              <>
                <span className="block break-words">{l.use.name}</span>
                <Segmented label={l.use.name} options={LEFT} value={l.left} onChange={(left) => patch(n, { left })} />
              </>
            ) : (
              <div className="grid grid-cols-[minmax(0,1fr)_6rem] items-end gap-2">
                <Field label={`${l.use.name}, used of ${amountText({ amount_milli: l.use.have_milli, unit: l.use.unit })}`} inputMode="decimal" value={l.amount} onChange={(e) => patch(n, { amount: e.target.value })} />
                <select aria-label={`Unit for ${l.use.name}`} className={`${INPUT} h-[50px]`} value={l.typed} onChange={(e) => patch(n, { typed: e.target.value as TypedUnit })}>
                  {Object.entries(TYPED_UNITS)
                    .filter(([, t]) => t.unit === l.use.unit)
                    .map(([unit, { label }]) => (
                      <option key={unit} value={unit}>
                        {label}
                      </option>
                    ))}
                </select>
              </div>
            )}
          </div>
        ))}
        {wrong && <ErrorText>{wrong}</ErrorText>}
        {m.error && <ErrorText>{m.error.text}</ErrorText>}
        {offline && <p className="text-sm text-muted">{offline}</p>}
        <Button type="submit" variant="primary" className="w-full" disabled={m.busy || offline !== null}>
          Save
        </Button>
      </form>
    </Frame>
  );
}

// ---- food rules ----

const DIETS = ["Vegetarian", "Vegan", "Pescatarian"];

function Rules({ data, m, offline, onClose }: Shared & { data: MealsData; onClose: () => void }) {
  const has = (diet: string) => data.diet.some((d) => d.toLowerCase() === diet.toLowerCase());
  return (
    <Frame title="Food rules and basics" onClose={onClose}>
      <div className="space-y-6" data-testid="food-rules">
        <div className="space-y-2 rounded-md bg-sunken p-3 text-sm">
          <p className="font-semibold">{NO_GUARANTEE}</p>
          <p>{RULES_ARE_SENT}</p>
          <p>Everybody in the group sees them. Write products only, not whose rule it is or why.</p>
        </div>
        <Words kind="never" title="Never use" hint="A meal that names one is left out. The app compares words as you wrote them. Add them in every language your group uses." names={data.never} m={m} offline={offline} />
        <Words kind="diet" title="Diet" hint="Claude is asked to follow it. The app cannot check it." names={data.diet} m={m} offline={offline}>
          <div className="flex flex-wrap gap-2">
            {DIETS.filter((d) => !has(d)).map((d) => (
              <Chip key={d} disabled={m.busy || offline !== null} onClick={() => void m.rule("diet", d, true)}>
                {d}
              </Chip>
            ))}
          </div>
        </Words>
        <Words kind="dislike" title="Dislikes" hint="Claude is asked to avoid them." names={data.dislikes} m={m} offline={offline} />
        <Words kind="basic" title="Basics at home" hint="Always counted as there, without an amount." names={data.basics} m={m} offline={offline} />
        {m.error && <ErrorText>{m.error.text}</ErrorText>}
        {offline && <p className="text-sm text-muted">{offline}</p>}
      </div>
    </Frame>
  );
}

function Words({ kind, title, hint, names, m, offline, children }: { kind: RuleKind; title: string; hint: string; names: string[]; m: Page; offline: string | null; children?: ReactNode }) {
  const [text, setText] = useState("");
  const off = m.busy || offline !== null;
  const add = async () => {
    if (text.trim() !== "" && (await m.rule(kind, text, true))) setText("");
  };
  return (
    <section aria-label={title} className="space-y-2">
      <Title>{title}</Title>
      <p className="px-1 text-sm text-muted">{hint}</p>
      {names.length > 0 && (
        <List>
          {names.map((name) => (
            <li key={name} className="flex items-center gap-2 py-1 pl-4 pr-1">
              <span className="min-w-0 flex-1 break-words">{name}</span>
              <Button variant="ghost" className="shrink-0 text-sm" aria-label={`Remove ${name} from “${title}”`} disabled={off} onClick={() => void m.rule(kind, name, false)}>
                Remove
              </Button>
            </li>
          ))}
        </List>
      )}
      {children}
      <form
        className="grid grid-cols-[minmax(0,1fr)_auto] items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void add();
        }}
      >
        <Field label={`Add to “${title}”`} aria-describedby={`sent-${kind}`} value={text} maxLength={100} onChange={(e) => setText(e.target.value)} />
        <Button type="submit" className="h-[50px]" disabled={off || text.trim() === ""}>
          Add
        </Button>
      </form>
      <p id={`sent-${kind}`} className="px-1 text-xs text-muted">
        Sent to Claude when somebody asks for ideas.
      </p>
    </section>
  );
}
