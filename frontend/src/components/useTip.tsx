import { useId, useState } from "react";

/** One tooltip per chart: the mark under the pointer or with focus. */
export function useTip() {
  const id = useId();
  const [active, setActive] = useState<string | null>(null);
  const bind = (key: string) => ({
    onMouseEnter: () => setActive(key),
    onMouseLeave: () => setActive((a) => (a === key ? null : a)),
    onFocus: () => setActive(key),
    onBlur: () => setActive((a) => (a === key ? null : a)),
    "aria-describedby": active === key ? id : undefined,
  });
  const tip = (key: string, text: string, className = "") =>
    active === key ? (
      <span id={id} role="tooltip" className={`pointer-events-none absolute z-10 whitespace-nowrap rounded-md border border-line bg-card px-2 py-1 text-xs font-medium text-ink shadow-segment ${className}`}>
        {text}
      </span>
    ) : null;
  return { bind, tip };
}
