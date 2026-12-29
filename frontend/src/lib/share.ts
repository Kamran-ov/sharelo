export type TextOutcome = "shared" | "cancelled" | "copied" | "manual";
export type FileOutcome = "shared" | "cancelled" | "downloaded";
export type ImageOutcome = FileOutcome;

const isAbort = (e: unknown) => e instanceof DOMException && e.name === "AbortError";

/**
 * Web Share, then the clipboard, then "manual" (the caller shows the text to copy by hand).
 * Both APIs exist only in secure contexts, so plain-http serving lands on "manual".
 * Must be called inside the tap with no await before it: iOS drops share() after the gesture.
 */
export async function shareText(text: string): Promise<TextOutcome> {
  if (typeof navigator.share === "function") {
    try {
      await navigator.share({ text });
      return "shared";
    } catch (e) {
      if (isAbort(e)) return "cancelled";
    }
  }
  return (await copyText(text)) ? "copied" : "manual";
}

/** Exists only in secure contexts; false = the person has to copy by hand. */
export async function copyText(text: string): Promise<boolean> {
  try {
    if (!navigator.clipboard?.writeText) return false;
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

export function downloadFile(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Shares a file where the browser can, otherwise downloads it (works without HTTPS). */
export async function shareFile(blob: Blob, filename: string, type = blob.type): Promise<FileOutcome> {
  const file = new File([blob], filename, { type });
  if (typeof navigator.share === "function" && navigator.canShare?.({ files: [file] })) {
    try {
      await navigator.share({ files: [file] });
      return "shared";
    } catch (e) {
      if (isAbort(e)) return "cancelled";
    }
  }
  downloadFile(blob, filename);
  return "downloaded";
}

/** The PNG cards of Balances and Year in review. */
export const shareImage = (blob: Blob, filename: string) => shareFile(blob, filename, "image/png");
