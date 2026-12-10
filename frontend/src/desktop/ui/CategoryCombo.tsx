import { useId, useMemo, useState, type KeyboardEvent } from "react";

import type { CategoryNode } from "../../api";
import { filterLeafOptions, labelMap, leafOptions, type CategoryOption } from "../../lib/categories";
import { INPUT } from "../../components/ui";

export type { CategoryOption };

/**
 * Every level-2 category a picker offers, as "Parent › Child" (058: archived, hidden and other
 * households' categories are left out; `lib/categories.ts` holds the rule).
 */
export const categoryOptions = (tree: CategoryNode[], current?: number | null): CategoryOption[] => leafOptions(tree, current);

export function filterOptions(options: CategoryOption[], text: string): CategoryOption[] {
  const q = text.trim().toLocaleLowerCase();
  if (!q) return options;
  return options.filter((o) => o.label.toLocaleLowerCase().includes(q));
}

/**
 * Category dropdown with search (052): typing filters, ↑/↓ move, Enter picks, Esc closes the list
 * first (and only then lets the cell or panel see Esc).
 */
export default function CategoryCombo({
  tree,
  value,
  onChange,
  label = "Category",
  autoFocus,
  className,
  onKeyDown,
  filter = false,
}: {
  tree: CategoryNode[];
  /** A filter offers archived/hidden categories too (marked), so old rows stay findable. */
  filter?: boolean;
  value: number | null;
  onChange: (id: number) => void;
  label?: string;
  autoFocus?: boolean;
  className?: string;
  onKeyDown?: (e: KeyboardEvent<HTMLInputElement>) => void;
}) {
  const options = useMemo(() => (filter ? filterLeafOptions(tree) : leafOptions(tree, value)), [tree, filter, value]);
  const current = (value !== null ? labelMap(tree).get(value) : undefined) ?? "";
  const [text, setText] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const listId = useId();
  const shown = filterOptions(options, text ?? "");

  const pick = (o: CategoryOption) => {
    onChange(o.id);
    setText(null);
    setOpen(false);
  };
  const key = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      setOpen(true);
      const step = e.key === "ArrowDown" ? 1 : -1;
      setActive((a) => (shown.length === 0 ? 0 : (a + step + shown.length) % shown.length));
      return;
    }
    if (e.key === "Enter" && open && shown[active]) {
      e.preventDefault();
      e.stopPropagation();
      pick(shown[active]);
      return;
    }
    if (e.key === "Escape" && open) {
      e.preventDefault();
      e.stopPropagation();
      e.nativeEvent.stopImmediatePropagation();
      setOpen(false);
      setText(null);
      return;
    }
    onKeyDown?.(e);
  };
  return (
    <div className="relative">
      <input
        role="combobox"
        aria-label={label}
        aria-expanded={open}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={open && shown[active] ? `${listId}-${shown[active].id}` : undefined}
        autoFocus={autoFocus}
        className={className ?? INPUT}
        value={text ?? current}
        onFocus={(e) => e.currentTarget.select()}
        onChange={(e) => {
          setText(e.target.value);
          setActive(0);
          setOpen(true);
        }}
        onBlur={() => {
          setOpen(false);
          setText(null);
        }}
        onKeyDown={key}
      />
      {open && (
        <ul id={listId} role="listbox" aria-label={`${label} options`} className="absolute left-0 right-0 top-full z-40 mt-1 max-h-64 overflow-y-auto rounded-md border border-line bg-card py-1 text-sm">
          {shown.length === 0 && <li className="px-3 py-2 text-muted">No match</li>}
          {shown.map((o, i) => (
            <li
              key={o.id}
              id={`${listId}-${o.id}`}
              role="option"
              aria-selected={i === active}
              className={`cursor-pointer px-3 py-2 ${i === active ? "bg-highlight-soft" : ""}`}
              onMouseDown={(e) => {
                e.preventDefault();
                pick(o);
              }}
            >
              {o.label}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
