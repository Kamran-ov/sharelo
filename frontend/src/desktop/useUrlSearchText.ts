import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { fromSearch } from "../lib/expenseFilters";

export const SEARCH_DEBOUNCE_MS = 300;

/**
 * The top-bar box as the Expenses table's text filter (059). The URL `q` is the filter (032);
 * the box holds what is being typed. One sync rule, so typing is never rewritten by its own echo:
 * the box takes the URL `q` only when it differs from the last value this box wrote — an outside
 * change (chip ✕, Clear all, back/forward, a link). The box text itself is never trimmed.
 */
export function useUrlSearchText(active: boolean): {
  text: string;
  setText: (t: string) => void;
  /** Write now (Enter, Escape) instead of after the debounce. */
  flush: (t?: string) => void;
} {
  const [params, setParams] = useSearchParams();
  const urlQ = active ? (fromSearch(params).q ?? "") : "";
  const [text, setTextState] = useState(urlQ);
  const lastWritten = useRef(urlQ);
  const typed = useRef(false);

  useEffect(() => {
    if (urlQ === lastWritten.current) return;
    lastWritten.current = urlQ;
    typed.current = false;
    setTextState(urlQ);
  }, [urlQ]);

  const write = useCallback(
    (t: string) => {
      typed.current = false;
      const q = t.trim();
      lastWritten.current = q;
      setParams(
        (prev) => {
          if ((fromSearch(prev).q ?? "") === q) return prev;
          // Only `q` changes: every other filter, the sort and any panel stay as they are.
          const next = new URLSearchParams(prev);
          if (q) next.set("q", q);
          else next.delete("q");
          return next;
        },
        { replace: true },
      );
    },
    [setParams],
  );

  useEffect(() => {
    if (!active || !typed.current) return;
    const t = setTimeout(() => write(text), SEARCH_DEBOUNCE_MS);
    return () => clearTimeout(t);
  }, [active, text, write]);

  const setText = useCallback((t: string) => {
    typed.current = true;
    setTextState(t);
  }, []);

  const flush = useCallback(
    (t?: string) => {
      const value = t ?? text;
      if (t !== undefined) setTextState(t);
      write(value);
    },
    [text, write],
  );

  return { text, setText, flush };
}
