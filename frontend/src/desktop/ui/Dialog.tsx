import { useEffect, useId, useRef, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from "react";

import { Button } from "../../components/ui";
import { useHoldLayout } from "../useIsDesktop";
import { focusables } from "./focus";

/**
 * Modal confirmation (052): focus starts on Cancel, Tab stays inside, Esc = Cancel, focus goes
 * back to whatever was focused before it opened. Without `onConfirm` it is an information
 * dialog with one Close button.
 */
export default function Dialog({
  title,
  children,
  confirmLabel,
  danger,
  busy,
  onConfirm,
  onCancel,
  cancelLabel = onConfirm ? "Cancel" : "Close",
}: {
  title: string;
  children?: ReactNode;
  confirmLabel?: string;
  danger?: boolean;
  busy?: boolean;
  onConfirm?: () => void;
  onCancel: () => void;
  cancelLabel?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  useHoldLayout();
  const cancel = useRef(onCancel);
  cancel.current = onCancel;
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    ref.current?.querySelector<HTMLButtonElement>("[data-cancel]")?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        cancel.current();
      }
    };
    document.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("keydown", onKey, true);
      opener?.focus?.();
    };
  }, []);
  const trap = (e: ReactKeyboardEvent) => {
    if (e.key !== "Tab" || !ref.current) return;
    const items = focusables(ref.current);
    if (items.length === 0) return;
    const first = items[0];
    const last = items[items.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  };
  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-overlay/60 p-6">
      <div
        ref={ref}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby={titleId}
        data-modal="true"
        onKeyDown={trap}
        className="w-full max-w-[440px] space-y-4 rounded-card bg-ground p-6 text-ink"
      >
        <h2 id={titleId} className="font-heading text-lg font-semibold">
          {title}
        </h2>
        {children && <div className="break-words text-md">{children}</div>}
        <div className="flex justify-end gap-2">
          <Button data-cancel onClick={onCancel}>
            {cancelLabel}
          </Button>
          {onConfirm && (
            <Button variant={danger ? "danger" : "primary"} disabled={busy} onClick={onConfirm}>
              {confirmLabel ?? "Confirm"}
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
