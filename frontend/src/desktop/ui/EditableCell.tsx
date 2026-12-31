import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

import { ApiError, type CategoryNode } from "../../api";
import { centsToInput, parseAmount } from "../../lib/money";
import { useHoldLayout } from "../useIsDesktop";
import CategoryCombo from "./CategoryCombo";

export type EditKind = "text" | "amount" | "date" | "category" | "select" | "multiline";

/** What a column needs for inline editing (052). Amounts travel as integer cents only. */
export interface CellEdit<T> {
  kind: EditKind;
  /** The stored value: text, cents, "YYYY-MM-DD" or a category id. */
  value: (row: T) => string | number | null;
  save: (row: T, value: string | number) => Promise<void>;
  /** Accessible name of the editor, e.g. "Description of Rent". */
  label: (row: T) => string;
  /** `select` (057): the choices; `value` then returns one of their values ("" = none). */
  options?: (row: T) => { value: string; label: string }[];
  /** 057: called instead of opening the editor; true = handled elsewhere (e.g. the side panel
   *  opened at this field), so the cell does not start editing. */
  intercept?: (row: T) => boolean;
}

export const AMOUNT_REQUIRED = "Enter an amount";

/** A save refused before any request (053 `inlineAmountBlock`): its message is shown as is. */
export class CellRefusal extends Error {}

function errorText(e: unknown): string {
  if (e instanceof ApiError) return e.detail || e.code;
  if (e instanceof CellRefusal) return e.message;
  return "Could not save";
}

const EDITOR = "h-8 w-full min-w-0 rounded-sm border border-line bg-card px-2 text-sm text-ink";

/**
 * One editable cell. The table owns which cell is editing; the cell owns the typed text, the
 * pending save and its error. Enter saves, Esc cancels, Tab saves and moves on; an error keeps
 * the editor open with what was typed.
 */
export function EditableCell<T>({
  row,
  edit,
  editing,
  tree,
  onStart,
  onDone,
  children,
}: {
  row: T;
  edit: CellEdit<T>;
  editing: boolean;
  tree?: CategoryNode[];
  onStart: () => void;
  onDone: (how: "saved" | "cancelled") => void;
  children: ReactNode;
}) {
  const stored = edit.value(row);
  const initialText = edit.kind === "amount" ? (typeof stored === "number" ? centsToInput(stored) : "") : String(stored ?? ""); // money-input: the amount editor
  const [text, setText] = useState(initialText);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const wasEditing = useRef(false);
  useHoldLayout(editing);

  useEffect(() => {
    if (editing) {
      setText(initialText);
      setError(null);
    } else if (wasEditing.current) {
      buttonRef.current?.focus();
    }
    wasEditing.current = editing;
  }, [editing]);

  const commit = async (value: string | number) => {
    if (busy) return;
    let out: string | number = value;
    if (edit.kind === "amount") {
      const cents = parseAmount(String(value));
      if (cents === null) {
        setError(AMOUNT_REQUIRED);
        return;
      }
      out = cents;
    }
    if (out === stored) {
      onDone("cancelled");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await edit.save(row, out);
      onDone("saved");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const begin = () => {
    if (edit.intercept?.(row)) return;
    onStart();
  };

  const key = (e: KeyboardEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => {
    if (e.key === "Enter" && edit.kind === "multiline" && e.shiftKey) {
      e.stopPropagation(); // 057: Shift+Enter is a new line in a note; Enter saves
    } else if (e.key === "Enter") {
      e.preventDefault();
      e.stopPropagation();
      void commit(text);
    } else if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      onDone("cancelled");
    } else if (e.key === "Tab") {
      void commit(text);
    } else {
      e.stopPropagation(); // arrow keys move the caret, not the table's row focus
    }
  };

  if (!editing) {
    return (
      <button
        ref={buttonRef}
        type="button"
        tabIndex={-1}
        data-editable="true"
        aria-label={`Edit ${edit.label(row)}`}
        className="w-full min-w-0 cursor-text rounded-sm px-1 hover:bg-sunken"
        onDoubleClick={(e) => {
          e.stopPropagation();
          begin();
        }}
        onClick={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === "F2") {
            e.preventDefault();
            e.stopPropagation();
            begin();
          }
        }}
      >
        {children}
      </button>
    );
  }
  const invalid = error !== null;
  return (
    <div className="flex flex-col gap-1" aria-busy={busy}>
      {edit.kind === "category" && tree ? (
        <CategoryCombo
          tree={tree}
          value={typeof stored === "number" ? stored : null}
          label={edit.label(row)}
          autoFocus
          className={EDITOR}
          onChange={(id) => void commit(id)}
          onKeyDown={(e) => {
            if (e.key === "Escape") {
              e.preventDefault();
              e.stopPropagation();
              onDone("cancelled");
            } else if (e.key === "Enter") {
              e.preventDefault();
              e.stopPropagation();
              onDone("cancelled");
            } else e.stopPropagation();
          }}
        />
      ) : edit.kind === "select" ? (
        <select
          autoFocus
          aria-label={edit.label(row)}
          aria-invalid={invalid}
          className={`${EDITOR} ${invalid ? "border-danger" : ""}`}
          value={text}
          disabled={busy}
          onChange={(e) => {
            setText(e.target.value);
            void commit(e.target.value);
          }}
          onKeyDown={key}
          onClick={(e) => e.stopPropagation()}
        >
          {text === "" && <option value="">—</option>}
          {(edit.options?.(row) ?? []).map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      ) : edit.kind === "multiline" ? (
        <textarea
          autoFocus
          rows={3}
          aria-label={edit.label(row)}
          aria-invalid={invalid}
          className={`${EDITOR} h-auto py-1 ${invalid ? "border-danger" : ""}`}
          value={text}
          disabled={busy}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={key}
          onClick={(e) => e.stopPropagation()}
        />
      ) : (
        <input
          autoFocus
          aria-label={edit.label(row)}
          aria-invalid={invalid}
          type={edit.kind === "date" ? "date" : "text"}
          inputMode={edit.kind === "amount" ? "decimal" : undefined}
          className={`${EDITOR} ${edit.kind === "amount" ? "text-right tabular-nums" : ""} ${invalid ? "border-danger" : ""}`}
          value={text}
          disabled={busy}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={key}
          onClick={(e) => e.stopPropagation()}
        />
      )}
      {error && (
        <p role="alert" className="text-xs text-danger">
          {error}
        </p>
      )}
    </div>
  );
}
