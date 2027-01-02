/**
 * From the lines of a receipt to what goes into the pantry (095, ADR 043), pure. Claude proposes the lines, this decides what
 * is ticked on the review screen, and the person decides the rest. The server adds a receipt once, whatever is sent.
 */
import type { components } from "../api/types";
import { addDays, type PackLine, type Place } from "./pantry";
import { nameKey, uids, type Line, type Unit } from "./shopping";

export type Reading = components["schemas"]["ReceiptReading"];
export type ReadLine = Reading["lines"][number];
export type Differs = NonNullable<Reading["differs"]>;

/** A product that came home in the last days is probably this one: the shopping was finished before the photo was read. */
export const JUST_CAME_DAYS = 3;

/** One line of the review screen. */
export interface ReviewLine {
  /** The id of the new pack: one per reading and line, so a second tap cannot make a second pack. */
  item: string;
  /** Its number in the reading; absent for a ticked product that is not on the receipt. */
  line?: number;
  printed?: string;
  sure: boolean;
  name: string;
  /** What the receipt or the group said about the name it came with. */
  food: boolean;
  readAs: string;
  /** The list's line, for a product that is not on the receipt. */
  ticked?: Line;
  /** Said here by hand; absent = as proposed. */
  into?: boolean;
  /** "It is food" or "not food", said here and remembered for the group. */
  said?: boolean;
}

/** `list`: it was ticked. `home`: it came in a moment ago. `left`: ticked, but the receipt does not have it. */
export type Group = "new" | "list" | "home" | "left" | "notFood";
export interface Sorted<T extends ReviewLine> {
  row: T;
  group: Group;
  into: boolean;
  /** The rows of the shopping list this line is. */
  rows: string[];
  /** When the pack that is there came in. */
  since?: string;
}

export interface Known {
  /** Ticked lines of the shopping list. */
  ticked: readonly Line[];
  atHome: readonly PackLine[];
  /** The group's own mark for a product. */
  mark: (name: string) => boolean | null | undefined;
  today: string;
}

/** What each line is, and whether it is ticked. Two lines of one product cannot both take the same rows, or the same pack. */
export function sortLines<T extends ReviewLine>(lines: readonly T[], known: Known): Sorted<T>[] {
  const list = [...known.ticked];
  const since = addDays(known.today, -JUST_CAME_DAYS);
  const home = known.atHome.filter((p) => p.since >= since);
  const take = <X extends { name: string }>(from: X[], key: string): X | undefined => {
    const at = from.findIndex((x) => nameKey(x.name) === key);
    return at < 0 ? undefined : from.splice(at, 1)[0];
  };
  return lines.map((row) => {
    const key = nameKey(row.name);
    const food = row.said ?? known.mark(row.name) ?? (key === nameKey(row.readAs) ? row.food : true);
    const fromList = row.ticked ?? take(list, key);
    const rows = fromList ? uids(fromList) : [];
    if (!food) return { row, group: "notFood", into: false, rows };
    if (row.ticked) return { row, group: "left", into: row.into ?? true, rows };
    if (fromList) return { row, group: "list", into: row.into ?? true, rows };
    const there = take(home, key);
    if (there) return { row, group: "home", into: row.into ?? false, rows, since: there.since };
    return { row, group: "new", into: row.into ?? true, rows };
  });
}

/** Ticked products that no line of the receipt took: in "Finish shopping" they are finished as always. */
export function notOnReceipt(lines: readonly ReviewLine[], ticked: readonly Line[]): Line[] {
  const keys = new Map<string, number>();
  for (const l of lines) if (!l.ticked) keys.set(nameKey(l.name), (keys.get(nameKey(l.name)) ?? 0) + 1);
  return ticked.filter((t) => {
    const key = nameKey(t.name);
    const n = keys.get(key) ?? 0;
    if (n > 0) keys.set(key, n - 1);
    return n === 0;
  });
}

// ---- what is sent ----

export type ConfirmBody = components["schemas"]["ConfirmReading"];
type Entry = ConfirmBody["put"][number];
export interface Values {
  name: string;
  amount_milli: number | null;
  unit: Unit;
  best_before: string | null;
  place?: Place;
}

/** `finish`: the whole shopping is over, so what stays out of the pantry leaves the list too. */
export function confirmBody(sorted: readonly Sorted<ReviewLine>[], values: (row: ReviewLine) => Values, on: string, finish: boolean): ConfirmBody {
  const put = sorted
    .filter((s) => s.into)
    .map(({ row, rows }): Entry => {
      const { place, ...rest } = values(row);
      return {
        item: row.item,
        items: rows,
        ...rest,
        ...(place && { place }),
        ...(row.said !== undefined && { food: row.said }),
        ...(row.line !== undefined && { line: row.line }),
      };
    });
  return { on, put, finish: finish ? sorted.filter((s) => !s.into).flatMap((s) => s.rows) : [] };
}
