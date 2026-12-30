import { useEffect, useRef, useState, type PointerEvent, type ReactNode, type WheelEvent } from "react";
import { createPortal } from "react-dom";

import { useHoldLayout } from "../desktop/useIsDesktop";
import Icon from "./Icon";

export interface ViewerPhoto {
  src: string;
  label: string;
  /** Not for a photo that is still only in the form. */
  download?: string;
}

const MAX = 8;
const DOUBLE_TAP_MS = 300;
const START = { scale: 1, x: 0, y: 0 };
const ROUND = "flex size-11 shrink-0 items-center justify-center rounded-pill bg-card text-ink disabled:opacity-40";

/** Full screen with zoom (070): pinch, wheel, double tap, + and −; ← → and Esc on a keyboard. */
export default function ReceiptViewer({ photos, start, onClose }: { photos: ViewerPhoto[]; start: number; onClose: () => void }) {
  useHoldLayout();
  const [at, setAt] = useState(start);
  const [view, setView] = useState(START);
  const [failed, setFailed] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const fingers = useRef(new Map<number, { x: number; y: number }>());
  const lastTap = useRef(0);
  const moved = useRef(false);
  const photo = photos[at];

  const go = (step: number) => {
    setAt((i) => Math.min(photos.length - 1, Math.max(0, i + step)));
    setView(START);
    setFailed(false);
  };
  const zoom = (by: number) =>
    setView((v) => {
      const scale = Math.min(MAX, Math.max(1, v.scale * by));
      return scale === 1 ? START : { scale, x: (v.x * scale) / v.scale, y: (v.y * scale) / v.scale };
    });

  const keys = useRef({ go, zoom, onClose });
  keys.current = { go, zoom, onClose };
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    root.current?.querySelector<HTMLElement>("[data-close]")?.focus();
    const onKey = (e: KeyboardEvent) => {
      const act = { Escape: () => keys.current.onClose(), ArrowLeft: () => keys.current.go(-1), ArrowRight: () => keys.current.go(1), "+": () => keys.current.zoom(1.5), "-": () => keys.current.zoom(1 / 1.5) }[e.key];
      if (e.key === "Tab") {
        // The form stays behind the photo: Tab goes round in here.
        const stops = [...(root.current?.querySelectorAll<HTMLElement>("button:not(:disabled), a[href]") ?? [])];
        const i = stops.indexOf(document.activeElement as HTMLElement);
        e.preventDefault();
        stops[(i + (e.shiftKey ? -1 : 1) + stops.length) % stops.length]?.focus();
      }
      if (act) {
        e.preventDefault();
        act();
      }
      // Before the form under it hears of it: Esc closes the photo, not the form, and N adds no expense.
      if (e.key !== "Enter" && e.key !== " ") e.stopPropagation();
    };
    window.addEventListener("keydown", onKey, true);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      if (opener && document.contains(opener)) opener.focus();
    };
  }, []);

  const down = (e: PointerEvent) => {
    e.currentTarget.setPointerCapture?.(e.pointerId);
    fingers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    moved.current = false;
  };
  const move = (e: PointerEvent) => {
    const before = fingers.current.get(e.pointerId);
    if (!before) return;
    const now = { x: e.clientX, y: e.clientY };
    const other = [...fingers.current].find(([id]) => id !== e.pointerId)?.[1];
    if (Math.hypot(now.x - before.x, now.y - before.y) > 2) moved.current = true;
    fingers.current.set(e.pointerId, now);
    if (other) {
      const was = Math.hypot(before.x - other.x, before.y - other.y);
      if (was > 0) zoom(Math.hypot(now.x - other.x, now.y - other.y) / was);
    } else {
      setView((v) => (v.scale === 1 ? v : { ...v, x: v.x + now.x - before.x, y: v.y + now.y - before.y }));
    }
  };
  const up = (e: PointerEvent) => {
    fingers.current.delete(e.pointerId);
    if (moved.current || e.type !== "pointerup") return;
    if (e.timeStamp - lastTap.current < DOUBLE_TAP_MS) {
      setView((v) => (v.scale === 1 ? { ...START, scale: 2.5 } : START));
      lastTap.current = 0;
    } else lastTap.current = e.timeStamp;
  };

  const button = (label: string, icon: ReactNode, onClick: () => void, disabled = false) => (
    <button type="button" aria-label={label} disabled={disabled} className={ROUND} onClick={onClick}>
      {icon}
    </button>
  );

  return createPortal(
    <div ref={root} role="dialog" aria-modal="true" aria-label={photo.label} data-modal="true" data-testid="receipt-viewer" className="fixed inset-0 z-50 flex flex-col bg-overlay" onClick={(e) => e.stopPropagation()}>
      <div className="absolute right-3 top-3 z-10 flex gap-2">
        {photo.download && (
          <a href={photo.download} download aria-label="Download" className={ROUND}>
            <Icon name="download" />
          </a>
        )}
        <button type="button" data-close aria-label="Close photo" className={ROUND} onClick={onClose}>
          <Icon name="close" />
        </button>
      </div>
      <div className="flex min-h-0 flex-1 touch-none items-center justify-center overflow-hidden" data-testid="receipt-stage" onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onWheel={(e: WheelEvent) => zoom(e.deltaY < 0 ? 1.2 : 1 / 1.2)}>
        {failed ? (
          <p role="alert" className="rounded-md bg-card p-4 text-ink">
            This photo could not be loaded.
          </p>
        ) : (
          <img key={photo.src} src={photo.src} alt={photo.label} draggable={false} data-scale={view.scale.toFixed(2)} className="max-h-full max-w-full select-none object-contain" style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.scale})` }} onError={() => setFailed(true)} />
        )}
      </div>
      <div className="absolute inset-x-0 bottom-4 flex items-center justify-center gap-2">
        {photos.length > 1 && button("Previous photo", <Icon name="chevronLeft" />, () => go(-1), at === 0)}
        {button("Zoom out", <Icon name="minus" />, () => zoom(1 / 1.5), view.scale === 1)}
        {button("Zoom in", <Icon name="plus" />, () => zoom(1.5), view.scale >= MAX)}
        {photos.length > 1 && button("Next photo", <Icon name="chevronRight" />, () => go(1), at === photos.length - 1)}
      </div>
    </div>,
    document.body,
  );
}
