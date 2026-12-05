import type { Me } from "../api";

// Pinned to UTC: the server clock, backups and deploy.log are UTC, so the date here matches the
// log and every viewer sees the same day whatever their own time zone.
const DAY = new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", day: "numeric", month: "short", year: "numeric" });

export function versionText(version: Me["version"] | undefined): string {
  if (!version?.commit) return "Version: development build";
  if (!version.deployed_at) return `Version ${version.commit}`;
  return `Version ${version.commit}, deployed ${DAY.format(new Date(version.deployed_at))}`;
}
