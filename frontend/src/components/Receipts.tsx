import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";

import { ApiError, type ExpenseRow, type GroupDetail } from "../api";
import { ACCEPT, fileSize, MAX_PER_EXPENSE, prepareReceipt, type Prepared } from "../lib/receiptImage";
import { discardUpload, receiptUrl, removeReceipt, retryUpload, sendReceipts, useReceipts, useUploads, type ChosenFile, type Receipt, type Upload, type WithReceipts } from "../lib/receiptUploads";
import { newId } from "../lib/newId";
import ConfirmFirst, { useMustConfirm } from "./ConfirmFirst";
import Icon from "./Icon";
import { useNeedsInternet } from "./Offline";
import ReadReceipt, { useReading } from "./ReadReceipt";
import ReceiptViewer, { type ViewerPhoto } from "./ReceiptViewer";
import { Button, ErrorText } from "./ui";
import { inDemo } from "../lib/demo";
import { NotInDemo } from "./Demo";

/** Ticket 070: the receipts of an expense, the same in the phone sheet and the desktop panel. */

const words = (e: unknown) => (e instanceof Error && e.message ? e.message : "This file cannot be read.");
const FULL = `An expense can have ${MAX_PER_EXPENSE} receipts at most.`;

/** After an upload or a removal: every expense list, and the group's storage figure. */
export function useReceiptRefresh(): () => Promise<unknown> {
  const qc = useQueryClient();
  return () => Promise.all([qc.invalidateQueries({ queryKey: ["expenses"] }), qc.invalidateQueries({ queryKey: ["group"] })]);
}

// ---- choosing ----

/** Files pasted or dropped while the desktop panel is open. A file dropped beside it does nothing: the browser would
 *  open it and the form would be lost. */
const panels: symbol[] = []; // the last one opened gets the file, when two panels are open

function usePasteAndDrop(on: boolean, onFiles: (files: File[]) => void) {
  const latest = useRef(onFiles);
  latest.current = onFiles;
  useEffect(() => {
    if (!on) return;
    const me = Symbol("panel");
    panels.push(me);
    const mine = () => panels[panels.length - 1] === me;
    const holdsFiles = (e: DragEvent) => !!e.dataTransfer?.types.includes("Files");
    const over = (e: DragEvent) => {
      if (holdsFiles(e)) e.preventDefault();
    };
    const drop = (e: DragEvent) => {
      if (!holdsFiles(e)) return;
      e.preventDefault();
      if (mine() && (e.target as Element | null)?.closest?.("aside")) latest.current([...(e.dataTransfer?.files ?? [])]);
    };
    const paste = (e: ClipboardEvent) => {
      const files = [...(e.clipboardData?.files ?? [])];
      if (files.length === 0 || !mine()) return; // text goes where it always went
      e.preventDefault();
      latest.current(files);
    };
    window.addEventListener("dragover", over);
    window.addEventListener("drop", drop);
    document.addEventListener("paste", paste);
    return () => {
      panels.splice(panels.indexOf(me), 1);
      window.removeEventListener("dragover", over);
      window.removeEventListener("drop", drop);
      document.removeEventListener("paste", paste);
    };
  }, [on]);
}

/** `photos`: one picture, and no PDF. */
export function PickButton({ label, icon, disabled, capture, photos, onFiles }: { label: string; icon: "camera" | "paperclip"; disabled: boolean; capture?: boolean; photos?: boolean; onFiles: (f: File[]) => void }) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <input
        ref={input}
        type="file"
        aria-label={label}
        className="hidden"
        accept={capture || photos ? "image/*" : ACCEPT}
        {...(capture ? { capture: "environment" as const } : { multiple: !photos })}
        onChange={(e) => {
          const files = [...(e.target.files ?? [])];
          e.target.value = "";
          onFiles(files);
        }}
      />
      <Button className="min-w-0 flex-1 text-sm" disabled={disabled} onClick={() => input.current?.click()}>
        <Icon name={icon} size={18} />
        {label}
      </Button>
    </>
  );
}

function Field({ desktop, count, note, error, onFiles, children }: { desktop: boolean; count: number; note?: ReactNode; error: string | null; onFiles: (files: File[]) => void; children: ReactNode }) {
  const full = count >= MAX_PER_EXPENSE;
  const confirm = useMustConfirm();
  if (inDemo() || confirm)
    return (
      <section aria-label="Receipts" className="space-y-2">
        <p className="text-sm text-muted">Receipts</p>
        {children}
        {inDemo() ? <NotInDemo what="receipts" /> : <ConfirmFirst to="add receipts" />}
        {error && <ErrorText>{error}</ErrorText>}
      </section>
    );
  return (
    <section aria-label="Receipts" className="space-y-2">
      <p className="text-sm text-muted">Receipts</p>
      {children}
      <div className="flex gap-2">
        {desktop ? (
          <PickButton label="Add files" icon="paperclip" disabled={full} onFiles={onFiles} />
        ) : (
          // Two buttons: one that takes photos and files does not offer the camera on every Android.
          <>
            <PickButton label="Take photo" icon="camera" capture disabled={full} onFiles={onFiles} />
            <PickButton label="Choose files" icon="paperclip" disabled={full} onFiles={onFiles} />
          </>
        )}
      </div>
      <p className="text-xs text-muted">
        {full ? FULL : desktop ? "Or drop a file here, or paste a picture. Photos and PDF, up to 10 MB." : "Photos and PDF, up to 10 MB."} Where a photo was taken is removed from it; a PDF stays as it is.{note && <> {note}</>}
      </p>
      {error && <ErrorText>{error}</ErrorText>}
    </section>
  );
}

const TILE = "relative flex size-20 shrink-0 items-center justify-center overflow-hidden rounded-md border border-line bg-sunken";

function Tile({ label, children, onOpen, href, onRemove, disabled }: { label: string; children: ReactNode; onOpen?: () => void; href?: string; onRemove?: () => void; disabled?: boolean }) {
  return (
    <li className="relative" data-testid="receipt">
      {href ? (
        <a href={href} download aria-label={`Download ${label}`} className={TILE}>
          {children}
        </a>
      ) : (
        <button type="button" aria-label={`Open ${label}`} disabled={!onOpen} className={TILE} onClick={onOpen}>
          {children}
        </button>
      )}
      {onRemove && (
        <button type="button" aria-label={`Remove ${label}`} disabled={disabled} className="absolute -right-2 -top-2 flex size-11 items-start justify-end" onClick={onRemove}>
          <span className="flex size-7 items-center justify-center rounded-pill border border-line bg-card text-ink">
            <Icon name="close" size={14} />
          </span>
        </button>
      )}
    </li>
  );
}

const PdfFace = ({ bytes }: { bytes: number }) => (
  <span className="flex flex-col items-center gap-1 text-xs text-muted">
    <Icon name="file" />
    PDF · {fileSize(bytes)}
  </span>
);

const Tiles = ({ children }: { children: ReactNode }) => <ul className="flex flex-wrap gap-3 pt-1 empty:hidden">{children}</ul>;

// ---- a new expense ----

export interface FormFile extends ChosenFile {
  prepared: (Prepared & { url: string }) | null;
}

/** The files chosen in the add form. They wait here until the expense is saved. */
export function useFormFiles(initial: FormFile[] = []) {
  const [files, setFiles] = useState<FormFile[]>(initial);
  const [error, setError] = useState<string | null>(null);
  const count = useRef(initial.length);
  count.current = files.length;

  const add = (picked: File[]) => {
    const room = MAX_PER_EXPENSE - count.current;
    setError(picked.length > room ? FULL : null);
    const next = picked.slice(0, Math.max(0, room)).map((file): FormFile => ({ uploadId: newId(), ready: prepareReceipt(file), prepared: null }));
    count.current += next.length;
    setFiles((cur) => [...cur, ...next]);
    for (const f of next)
      f.ready.then(
        (p) => setFiles((cur) => cur.map((x) => (x.uploadId === f.uploadId ? { ...x, prepared: { ...p, url: URL.createObjectURL(p.blob) } } : x))),
        (e: unknown) => {
          setFiles((cur) => cur.filter((x) => x.uploadId !== f.uploadId));
          setError(words(e));
        },
      );
  };
  const remove = (uploadId: string) => {
    setFiles((cur) => cur.filter((x) => x.uploadId !== uploadId));
    setError(null);
  };
  /** After "Save and add another": what was sent is gone, what was added while waiting stays. */
  const clear = (sent: FormFile[]) => setFiles((cur) => cur.filter((x) => !sent.some((s) => s.uploadId === x.uploadId)));
  return { files, error, add, remove, clear };
}

export type FormFiles = ReturnType<typeof useFormFiles>;

export function NewReceipts({ form, desktop = false }: { form: FormFiles; desktop?: boolean }) {
  const [open, setOpen] = useState<string | null>(null);
  usePasteAndDrop(!useMustConfirm() && desktop && !inDemo(), form.add);
  const photos = form.files.filter((f) => f.prepared?.kind === "photo");
  const label = (f: FormFile) => `receipt ${form.files.indexOf(f) + 1}`;
  return (
    <>
      <Field desktop={desktop} count={form.files.length} error={form.error} onFiles={form.add}>
        <Tiles>
          {form.files.map((f) => (
            <Tile key={f.uploadId} label={label(f)} onOpen={f.prepared?.kind === "photo" ? () => setOpen(f.uploadId) : undefined} onRemove={() => form.remove(f.uploadId)}>
              {f.prepared === null ? <span className="text-xs text-muted">Preparing…</span> : f.prepared.kind === "pdf" ? <PdfFace bytes={f.prepared.blob.size} /> : <img src={f.prepared.url} alt="" className="size-full object-cover" />}
            </Tile>
          ))}
        </Tiles>
      </Field>
      {open !== null && <ReceiptViewer photos={photos.map((f): ViewerPhoto => ({ src: f.prepared!.url, label: label(f) }))} start={Math.max(0, photos.findIndex((f) => f.uploadId === open))} onClose={() => setOpen(null)} />}
    </>
  );
}

// ---- a stored expense ----

/** `group`: for "Add to pantry" (095). */
export function StoredReceipts({ groupId, row, desktop = false, group }: { groupId: number; row: ExpenseRow; desktop?: boolean; group?: GroupDetail }) {
  const refresh = useReceiptRefresh();
  const canRead = useReading(group) !== null;
  const offline = useNeedsInternet();
  const [reading, setReading] = useState<string | null>(null);
  const receipts = useReceipts(row);
  const uploads = useUploads().filter((u) => u.expenseId === row.id);
  const [open, setOpen] = useState<string | null>(null);
  const [asking, setAsking] = useState<Receipt | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const count = receipts.length + uploads.length;

  const add = (picked: File[]) => {
    const room = MAX_PER_EXPENSE - count;
    setError(picked.length > room ? FULL : null);
    const files = picked.slice(0, Math.max(0, room)).map((file): ChosenFile => ({ uploadId: newId(), ready: prepareReceipt(file) }));
    // Handled where it is sent; without this the browser would report it a second time.
    for (const f of files) f.ready.catch(() => undefined);
    sendReceipts({ groupId, expenseId: row.id, description: row.description, refresh }, files);
  };
  usePasteAndDrop(desktop && !useMustConfirm(), add);

  const remove = async () => {
    if (!asking) return;
    setBusy(true);
    setError(null);
    try {
      await removeReceipt(groupId, row.id, asking);
      setAsking(null);
      void refresh();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail || e.code : words(e));
    } finally {
      setBusy(false);
    }
  };

  const photos = receipts.filter((r) => r.kind === "photo");
  const label = (r: Receipt) => `receipt ${receipts.indexOf(r) + 1}`;
  const url = (r: Receipt, query = "") => receiptUrl(groupId, row.id, r.id, query);
  return (
    <>
      <Field desktop={desktop} count={count} error={error} note="Receipts are added and removed at once, without Save." onFiles={add}>
        <Tiles>
          {receipts.map((r) =>
            r.kind === "pdf" ? (
              <Tile key={r.id} label={label(r)} href={url(r)} onRemove={() => setAsking(r)} disabled={busy}>
                <PdfFace bytes={r.bytes} />
              </Tile>
            ) : (
              <Tile key={r.id} label={label(r)} onOpen={() => setOpen(r.id)} onRemove={() => setAsking(r)} disabled={busy}>
                <img src={url(r, "?size=preview")} alt="" className="size-full object-cover" />
              </Tile>
            ),
          )}
          {uploads.map((u) => (
            <li key={u.uploadId} className={`${TILE} text-xs text-muted`} data-testid="receipt-uploading">
              {u.state === "failed" ? "Not saved" : "Uploading…"}
            </li>
          ))}
        </Tiles>
        {canRead && photos.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {photos.map((r) => (
              <Button key={r.id} className="text-sm" disabled={offline !== null} onClick={() => setReading(r.id)}>
                <Icon name="jar" size={18} />
                {photos.length === 1 ? "Add to pantry" : `Add ${label(r)} to pantry`}
              </Button>
            ))}
          </div>
        )}
        {asking && (
          <div role="alertdialog" aria-label="Confirm remove" className="space-y-2 rounded-card border border-danger bg-danger-soft p-3 text-sm">
            <p>Remove {label(asking)}?</p>
            <div className="flex gap-2">
              <Button className="flex-1" onClick={() => setAsking(null)}>
                Keep it
              </Button>
              <Button variant="danger" className="flex-1" disabled={busy} onClick={() => void remove()}>
                Remove
              </Button>
            </div>
          </div>
        )}
      </Field>
      {open !== null && <ReceiptViewer photos={photos.map((r): ViewerPhoto => ({ src: url(r), label: label(r), download: url(r, "?download=1") }))} start={Math.max(0, photos.findIndex((r) => r.id === open))} onClose={() => setOpen(null)} />}
      {reading !== null && group && <ReadReceipt group={group} source={{ expenseId: row.id, receiptId: reading }} onClose={() => setReading(null)} />}
    </>
  );
}

// ---- lists and notices ----

/** The paperclip of a list row, and "uploading…" while a file is on its way. */
export function ReceiptMark({ row }: { row: WithReceipts }) {
  const n = useReceipts(row).length;
  const waiting = useUploads().filter((u) => u.expenseId === row.id && u.state === "waiting").length;
  if (n + waiting === 0) return null;
  return (
    <span className="inline-flex items-center gap-1 whitespace-nowrap text-xs font-normal text-muted" data-testid="receipt-mark">
      {n > 0 && (
        <span className="inline-flex items-center gap-0.5" title={n === 1 ? "1 receipt" : `${n} receipts`}>
          <Icon name="paperclip" size={14} />
          <span aria-hidden="true">{n > 1 ? n : ""}</span>
          <span className="sr-only">{n === 1 ? "1 receipt" : `${n} receipts`}</span>
        </span>
      )}
      {waiting > 0 && <span>{waiting === 1 ? "1 receipt uploading…" : `${waiting} receipts uploading…`}</span>}
    </span>
  );
}

function Failed({ upload }: { upload: Upload }) {
  return (
    <div role="alert" className="flex items-center justify-between gap-2 rounded-md border border-danger bg-card px-4 py-2 text-sm text-ink shadow-fab">
      <span className="min-w-0 break-words">
        <strong className="font-semibold">Receipt for {upload.description} not saved.</strong> {upload.error}
      </span>
      <span className="flex shrink-0">
        {upload.retry && (
          <button type="button" className="min-h-11 px-2 font-semibold text-primary underline" onClick={() => retryUpload(upload.uploadId)}>
            Retry
          </button>
        )}
        <button type="button" className="min-h-11 px-2 text-muted underline" onClick={() => discardUpload(upload.uploadId)}>
          Discard
        </button>
      </span>
    </div>
  );
}

/** Uploads that failed, on every page and until somebody answers. At the top, where no Save button is. */
export function UploadNotices() {
  const failed = useUploads().filter((u) => u.state === "failed");
  if (failed.length === 0) return null;
  return (
    <div className="fixed left-1/2 top-2 z-40 w-[calc(100%-1rem)] max-w-[464px] -translate-x-1/2 space-y-2" data-testid="upload-notices">
      {failed.map((u) => (
        <Failed key={u.uploadId} upload={u} />
      ))}
    </div>
  );
}

/** Group settings: what the files take. */
export function ReceiptStorage({ storage }: { storage?: { files: number; bytes: number; deleted_bytes: number } }) {
  if (!storage) return null;
  return (
    <p className="text-sm text-muted" data-testid="receipt-storage">
      Receipts: {storage.files === 1 ? "1 file" : `${storage.files.toLocaleString("en-US")} files`}
      {storage.files > 0 && `, ${fileSize(storage.bytes)}`}
      {storage.deleted_bytes > 0 && ` · ${fileSize(storage.deleted_bytes)} deleted, erased within 30 days`}
    </p>
  );
}
