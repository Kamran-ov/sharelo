import { useEffect, useId, useRef, type ReactNode } from "react";

import Icon from "../../components/Icon";
import { useHoldLayout } from "../useIsDesktop";

/**
 * Right-hand panel for details, edit and add (052). Not modal: no scrim, the list beside it stays
 * visible and clickable. Focus moves in on opening and back to the opener on closing; Esc closes
 * unless a modal Dialog on top handles it first. The effect runs once per opening (044 class 23:
 * re-running it took focus from the field being typed in).
 */
export default function SidePanel({ title, onClose, children, footer }: { title: string; onClose: () => void; children: ReactNode; footer?: ReactNode }) {
  const ref = useRef<HTMLElement>(null);
  const titleId = useId();
  useHoldLayout();
  const closeRef = useRef(onClose);
  useEffect(() => {
    closeRef.current = onClose;
  }, [onClose]);
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    const panel = ref.current;
    const first = panel?.querySelector<HTMLElement>("[autofocus], input, select, textarea");
    (first ?? panel)?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      if (document.querySelector("[data-modal='true']")) return;
      closeRef.current();
    };
    document.addEventListener("keydown", onKey);
    // The desktop main area makes room for the panel, so the list beside it stays fully visible.
    const root = document.documentElement;
    root.dataset.panelOpen = String(Number(root.dataset.panelOpen ?? 0) + 1);
    return () => {
      const left = Number(root.dataset.panelOpen ?? 1) - 1;
      if (left > 0) root.dataset.panelOpen = String(left);
      else delete root.dataset.panelOpen;
      document.removeEventListener("keydown", onKey);
      if (opener && document.contains(opener)) opener.focus();
    };
  }, []);
  return (
    <aside
      ref={ref}
      tabIndex={-1}
      role="dialog"
      aria-modal="false"
      aria-labelledby={titleId}
      data-testid="side-panel"
      className="fixed bottom-0 right-0 top-0 z-30 flex w-(--panel-width) max-w-full flex-col border-l border-line bg-ground text-ink outline-none"
    >
      <div className="flex min-h-(--topbar-height) items-center justify-between gap-2 border-b border-line px-6">
        <h2 id={titleId} className="min-w-0 break-words font-heading text-lg font-semibold">
          {title}
        </h2>
        <button type="button" aria-label="Close" className="flex size-10 shrink-0 items-center justify-center rounded-md text-muted hover:bg-sunken" onClick={onClose}>
          <Icon name="close" />
        </button>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">{children}</div>
      {footer && <div className="border-t border-line px-6 py-4">{footer}</div>}
    </aside>
  );
}
