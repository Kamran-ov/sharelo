import { useEffect } from "react";

import { useHoldLayout } from "../desktop/useIsDesktop";

/** 069: every notice with Undo stays 10 seconds; one without only says something. */
export const UNDO_MS = 10_000;
export const NOTICE_MS = 5000;

/**
 * Without `onUndo` it is a plain notice. `until` (ms since epoch) keeps the time running when the
 * notice moves into an open form (`inline`), where it must not cover Save, and back.
 */
export default function Toast({ message, onUndo, action, onDone, until, inline }: { message: string; onUndo?: () => void; /** 094: what to do next, beside Undo. */ action?: { label: string; run: () => void }; onDone: () => void; until?: number; inline?: boolean }) {
  const undoable = onUndo !== undefined;
  useHoldLayout(undoable);
  useEffect(() => {
    const timer = setTimeout(onDone, until !== undefined ? Math.max(0, until - Date.now()) : undoable ? UNDO_MS : NOTICE_MS);
    return () => clearTimeout(timer);
  }, [onDone, until, undoable]);
  const place = inline ? "mb-4 w-full" : "fixed bottom-20 left-1/2 z-30 w-[calc(100%-2rem)] max-w-[448px] -translate-x-1/2";
  return (
    <div role="status" className={`${place} flex items-center justify-between rounded-md bg-ink px-4 text-ground`}>
      <span className="min-h-11 min-w-0 break-words py-3">{message}</span>
      {action && (
        <button type="button" className="min-h-11 shrink-0 px-2 font-semibold text-ground underline" onClick={action.run}>
          {action.label}
        </button>
      )}
      {onUndo && (
        <button type="button" className="min-h-11 px-2 font-semibold text-ground underline" onClick={onUndo}>
          Undo
        </button>
      )}
    </div>
  );
}
