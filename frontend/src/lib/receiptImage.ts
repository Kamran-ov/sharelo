/**
 * What happens to a chosen receipt file before the upload (070): photos are made smaller, turned upright and
 * written again, so the place they were taken at stays on the device. The server does all of it again
 * (`backend/ledger/services/receipt_images.py`); this saves data and time.
 */

export const MAX_FILE_BYTES = 10_485_760;
/** The server refuses more; checked here first, so nobody waits for an upload to hear it. */
export const MAX_PER_EXPENSE = 5;
export const ACCEPT = "image/jpeg,image/png,image/webp,image/heic,image/heif,application/pdf";
const LONG_SIDE = 2000;
const SHORT_SIDE = 1000;
const QUALITY = 0.85;

export type ReceiptKind = "photo" | "pdf";
export interface Prepared {
  kind: ReceiptKind;
  blob: Blob;
}

/** Why a file cannot be added, in words for the person. */
export class ReceiptFileError extends Error {}

const NOT_SUPPORTED = "Only photos (JPEG, PNG, WebP) and PDF files can be added.";
const HEIC = "This browser cannot read iPhone photos (HEIC). Open it on your iPhone or save it as JPEG.";

/** The same rule and rounding as the server's `fitted` (shared fixture 070_receipt_sizes.json): long side to 2000, but the
 *  short side never below 1000, or a long till receipt could not be read any more. */
export function fitted(width: number, height: number): [number, number] {
  const small = Math.min(width, height);
  const big = Math.max(width, height);
  const [top, bottom] = LONG_SIDE * small >= SHORT_SIDE * big ? [LONG_SIDE, big] : [SHORT_SIDE, small];
  if (top >= bottom) return [width, height];
  const shrink = (side: number) => Math.max(1, Math.floor((side * top * 2 + bottom) / (bottom * 2)));
  return [shrink(width), shrink(height)];
}

export type Sniffed = ReceiptKind | "heic" | null;

/** From the first 12 bytes; a file's name and type are only what somebody called it. */
export function sniff(b: Uint8Array): Sniffed {
  const text = String.fromCharCode(...b.slice(0, 12));
  if (text.startsWith("\xff\xd8\xff") || text.startsWith("\x89PNG\r\n\x1a\n")) return "photo";
  if (text.startsWith("RIFF") && text.slice(8, 12) === "WEBP") return "photo";
  if (text.startsWith("%PDF-")) return "pdf";
  if (text.slice(4, 8) === "ftyp" && /^(hei|hev|mif1|msf1)/.test(text.slice(8, 12))) return "heic";
  return null;
}

/** Draws the picture upright in its new size. Browsers apply the photo's direction to an <img> by themselves, also when
 *  it is drawn, and a canvas knows nothing of the file it came from: no place, no comment. */
async function redraw(file: Blob): Promise<Blob> {
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const [width, height] = fitted(img.naturalWidth, img.naturalHeight);
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("no canvas");
    ctx.fillStyle = "white"; // paper: a PNG can be transparent, a JPEG cannot
    ctx.fillRect(0, 0, width, height);
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(img, 0, 0, width, height);
    const blob = await new Promise<Blob | null>((done) => canvas.toBlob(done, "image/jpeg", QUALITY));
    if (!blob) throw new Error("no picture");
    return blob;
  } finally {
    URL.revokeObjectURL(url);
  }
}

export async function prepareReceipt(file: Blob, draw: (f: Blob) => Promise<Blob> = redraw): Promise<Prepared> {
  let kind: Sniffed;
  try {
    kind = sniff(new Uint8Array(await file.slice(0, 12).arrayBuffer()));
  } catch {
    throw new ReceiptFileError("This file cannot be read.");
  }
  if (kind === null) throw new ReceiptFileError(NOT_SUPPORTED);
  if (kind === "pdf") {
    if (file.size > MAX_FILE_BYTES) throw new ReceiptFileError("The file is larger than 10 MB.");
    return { kind, blob: file };
  }
  let blob: Blob;
  try {
    blob = await draw(file);
  } catch {
    throw new ReceiptFileError(kind === "heic" ? HEIC : "This picture cannot be read.");
  }
  if (blob.size > MAX_FILE_BYTES) throw new ReceiptFileError("The file is larger than 10 MB.");
  return { kind: "photo", blob };
}

/** "0.4 MB", "96 MB", "1.2 GB": what the group settings and a PDF tile say. */
export function fileSize(bytes: number): string {
  const mb = bytes / 1e6;
  if (mb >= 1000) return `${(mb / 1000).toFixed(1)} GB`;
  if (mb >= 10) return `${Math.round(mb)} MB`;
  return `${Math.max(0.1, mb).toFixed(1)} MB`;
}
