import fs from "node:fs";
import path from "node:path";

import { expect } from "@playwright/test";

import { mailDir } from "../playwright.config";
import { worker } from "./helpers";

// The current worker's backend writes here (playwright.config.ts webServer env).
const dir = () => mailDir(worker());

/** Empties the directory Django's file email backend writes to (E2E mode only). */
export function clearMail() {
  const DIR = dir();
  fs.rmSync(DIR, { recursive: true, force: true });
  fs.mkdirSync(DIR, { recursive: true });
}

function mailsTo(email: string): string[] {
  const DIR = dir();
  if (!fs.existsSync(DIR)) return [];
  return fs
    .readdirSync(DIR)
    .map((name) => path.join(DIR, name))
    .sort((a, b) => fs.statSync(a).mtimeMs - fs.statSync(b).mtimeMs)
    .map((file) => fs.readFileSync(file, "utf8"))
    .flatMap((text) => text.split(/^-{79}$/m))
    .filter((msg) => msg.includes(`To: ${email}`));
}

/** The path (no origin) of the newest link in a mail to `email` whose path starts with `prefix`. */
/** The newest mail to `email` whose text contains `needle`. */
export async function latestMailWith(email: string, needle: string): Promise<string> {
  let found: string | undefined;
  await expect
    .poll(() => {
      found = mailsTo(email).filter((m) => m.includes(needle)).at(-1);
      return found;
    }, { message: `a mail to ${email} containing ${needle}` })
    .toBeTruthy();
  return found!;
}

export async function latestLink(email: string, prefix: "/reset/" | "/verify/" | "/confirm-email/" | "/sign-up/"): Promise<string> {
  let link: string | undefined;
  await expect
    .poll(() => {
      const msg = mailsTo(email).at(-1) ?? "";
      const match = msg.match(new RegExp(`https?://[^\\s"<]+(${prefix}[^\\s"<]+)`));
      link = match?.[1];
      return link;
    }, { message: `a mail to ${email} with a ${prefix} link` })
    .toBeTruthy();
  return link!;
}
