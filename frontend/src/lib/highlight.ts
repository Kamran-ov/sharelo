// Ticket 055: the matched text of a search (032) highlighted in the desktop expenses table.
//
// The server matches every whitespace word of `q` as a substring of
// `sharelo_fold(description || notes || merchant_key)` = lower(unaccent(...)). This mirrors the
// fold per character (NFD, combining marks dropped, lower case) and keeps a map from the folded
// text back to the original indexes, so a mark always covers original characters.
//
// It is a display aid, not the filter: `unaccent` also maps letters NFD leaves alone (ø → o,
// æ → ae, ß → ss). Where the two folds differ the row was still matched by the server, but the
// text stays unmarked — never a mark on the wrong characters.

export interface Part {
  text: string;
  match: boolean;
}

const MARKS = /\p{M}/gu;

function foldChar(ch: string): string {
  return ch.normalize("NFD").replace(MARKS, "").toLowerCase();
}

/** The folded text and, per folded UTF-16 unit, the index of the original character it came from. */
function fold(text: string): { folded: string; from: number[] } {
  let folded = "";
  const from: number[] = [];
  let i = 0;
  for (const ch of text) {
    const f = foldChar(ch);
    folded += f;
    for (let k = 0; k < f.length; k++) from.push(i);
    i += ch.length;
  }
  return { folded, from };
}

export function highlightParts(text: string, q: string | undefined | null): Part[] {
  const words = (q ?? "")
    .split(/\s+/)
    .map((w) => fold(w).folded)
    .filter((w) => w.length > 0);
  if (words.length === 0 || text.length === 0) return [{ text, match: false }];
  const { folded, from } = fold(text);
  const ranges: [number, number][] = [];
  for (const word of words) {
    let at = folded.indexOf(word);
    while (at !== -1) {
      const start = from[at];
      const lastFrom = from[at + word.length - 1];
      // end = just past the original character the match's last folded unit came from
      const end = lastFrom + (text.codePointAt(lastFrom)! > 0xffff ? 2 : 1);
      ranges.push([start, end]);
      at = folded.indexOf(word, at + 1);
    }
  }
  if (ranges.length === 0) return [{ text, match: false }];
  ranges.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const merged: [number, number][] = [];
  for (const r of ranges) {
    const last = merged[merged.length - 1];
    if (last && r[0] <= last[1]) last[1] = Math.max(last[1], r[1]);
    else merged.push([r[0], r[1]]);
  }
  const parts: Part[] = [];
  let pos = 0;
  for (const [s, e] of merged) {
    if (s > pos) parts.push({ text: text.slice(pos, s), match: false });
    parts.push({ text: text.slice(s, e), match: true });
    pos = e;
  }
  if (pos < text.length) parts.push({ text: text.slice(pos), match: false });
  return parts;
}

/** The same per-character fold as the marks, for plain matching (056: group name search). */
export function foldText(text: string): string {
  return fold(text).folded;
}
