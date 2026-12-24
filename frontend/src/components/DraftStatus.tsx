import type { SaveState } from "../pages/useRowDrafts";

/** Ticket 064: what happened to the choices made in the review. A failed save is said, with Retry. */
export default function DraftStatus({ save, onRetry }: { save: SaveState; onRetry: () => void }) {
  if (save.state === "error")
    return (
      <span role="alert" data-testid="draft-status" className="inline-flex flex-wrap items-center gap-2 text-sm text-danger">
        <span className="break-words">Not saved: {save.error}</span>
        <button type="button" className="min-h-8 px-1 font-medium text-primary underline" onClick={onRetry}>
          Retry
        </button>
      </span>
    );
  return (
    <span role="status" data-testid="draft-status" className="text-xs text-muted">
      {save.state === "saving" ? "Saving…" : save.state === "saved" ? "Saved" : ""}
    </span>
  );
}
