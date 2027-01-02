// 2 px stroke line icons, round caps, drawn in currentColor (docs/design/README.md "Icons").
const PATHS = {
  plus: "M12 5v14M5 12h14",
  chevronDown: "M6 9l6 6 6-6",
  chevronLeft: "M15 6l-6 6 6 6",
  chevronRight: "M9 6l6 6-6 6",
  arrowUp: "M12 19V5M5 12l7-7 7 7",
  trend: "M3 17l6-6 4 4 8-8M15 7h6v6",
  chart: "M4 20V10M10 20V4M16 20v-7M22 20H2",
  close: "M6 6l12 12M18 6L6 18",
  list: "M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01",
  scale: "M12 4v16M5 8h14M5 8l-3 6a3 3 0 006 0zM19 8l-3 6a3 3 0 006 0zM8 20h8",
  repeat: "M17 2l4 4-4 4M3 11V9a3 3 0 013-3h15M7 22l-4-4 4-4M21 13v2a3 3 0 01-3 3H3",
  settings: "M12 15a3 3 0 100-6 3 3 0 000 6zM19.4 15a1.7 1.7 0 00.3 1.8l.1.1a2 2 0 11-2.8 2.8l-.1-.1a1.7 1.7 0 00-1.8-.3 1.7 1.7 0 00-1 1.5V21a2 2 0 11-4 0v-.1a1.7 1.7 0 00-1.1-1.5 1.7 1.7 0 00-1.8.3l-.1.1a2 2 0 11-2.8-2.8l.1-.1a1.7 1.7 0 00.3-1.8 1.7 1.7 0 00-1.5-1H3a2 2 0 110-4h.1a1.7 1.7 0 001.5-1.1 1.7 1.7 0 00-.3-1.8l-.1-.1a2 2 0 112.8-2.8l.1.1a1.7 1.7 0 001.8.3H9a1.7 1.7 0 001-1.5V3a2 2 0 114 0v.1a1.7 1.7 0 001 1.5 1.7 1.7 0 001.8-.3l.1-.1a2 2 0 112.8 2.8l-.1.1a1.7 1.7 0 00-.3 1.8V9a1.7 1.7 0 001.5 1H21a2 2 0 110 4h-.1a1.7 1.7 0 00-1.5 1z",
  jar: "M7 3h10v4H7zM6 7h12a1 1 0 011 1v11a2 2 0 01-2 2H7a2 2 0 01-2-2V8a1 1 0 011-1zM5 12h14M5 17h14",
  cart: "M3 4h2l2.4 11h11l2-8H6.2M9 20h.01M18 20h.01",
  food: "M4 3v8a3 3 0 003 3v7M7 3v8M10 3v8a3 3 0 01-3 3M17 3c-2 0-3 2-3 5s1 4 3 4v9",
  home: "M3 11l9-7 9 7M5 10v10h14V10",
  car: "M5 16l1.5-5h11l1.5 5M4 16h16v3H4zM7 19v2M17 19v2",
  bolt: "M13 2L4 14h7l-1 8 9-12h-7z",
  ticket: "M3 8a2 2 0 002-2h14a2 2 0 002 2v2a2 2 0 000 4v2a2 2 0 00-2 2H5a2 2 0 00-2-2v-2a2 2 0 000-4z",
  heart: "M12 20s-7-4.4-7-10a4 4 0 017-2.6A4 4 0 0119 10c0 5.6-7 10-7 10z",
  tag: "M3 12V4h8l10 10-8 8zM7.5 7.5h.01",
  share: "M4 12v7a1 1 0 001 1h14a1 1 0 001-1v-7M16 6l-4-4-4 4M12 2v13",
  upload: "M4 17v2a1 1 0 001 1h14a1 1 0 001-1v-2M7 9l5-5 5 5M12 4v12",
  // ticket 029: budget states, so a state is never shown by colour alone
  warning: "M12 3l10 18H2zM12 10v5M12 18h.01",
  over: "M12 21a9 9 0 100-18 9 9 0 000 18zM12 7v6M12 16.5h.01",
  // ticket 052: desktop shell
  search: "M11 18a7 7 0 100-14 7 7 0 000 14zM21 21l-5-5",
  sidebar: "M4 4h16v16H4zM9 4v16",
  logout: "M9 21H5a2 2 0 01-2-2V5a2 2 0 012-2h4M16 17l5-5-5-5M21 12H9",
  user: "M12 12a4 4 0 100-8 4 4 0 000 8zM4 21a8 8 0 0116 0",
  keyboard: "M3 6h18v12H3zM7 10h.01M11 10h.01M15 10h.01M7 14h10",
  arrowDown: "M12 5v14M5 12l7 7 7-7",
  // ticket 058: icons a household can give its own categories (server list categories.ICONS)
  paw: "M8 10a2 2 0 100-4 2 2 0 000 4zM16 10a2 2 0 100-4 2 2 0 000 4zM5 14a2 2 0 100-4 2 2 0 000 4zM19 14a2 2 0 100-4 2 2 0 000 4zM12 21c-2.5 0-5-1.5-5-4s2.5-4 5-4 5 1.5 5 4-2.5 4-5 4z",
  gift: "M4 10h16v10H4zM3 7h18v3H3zM12 7v13M12 7c-1.5-3-5-3-5-1s3 1 5 1zM12 7c1.5-3 5-3 5-1s-3 1-5 1z",
  plane: "M21 16v-2l-8-5V3.5a1.5 1.5 0 00-3 0V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5z",
  book: "M4 19a2 2 0 012-2h14V3H6a2 2 0 00-2 2zM4 19a2 2 0 002 2h14v-4",
  // ticket 070: receipts
  camera: "M4 8h3l2-3h6l2 3h3v11H4zM12 17a3.5 3.5 0 100-7 3.5 3.5 0 000 7z",
  paperclip: "M20 11l-8.5 8.5a5 5 0 01-7-7L13 4a3.3 3.3 0 014.7 4.7L9.4 17a1.6 1.6 0 01-2.3-2.3L14.5 7.3",
  file: "M6 3h8l4 4v14H6zM14 3v4h4",
  download: "M4 17v2a1 1 0 001 1h14a1 1 0 001-1v-2M7 11l5 5 5-5M12 16V4",
  minus: "M5 12h14",
  // ticket 093: shopping list
  check: "M5 12.5l4.5 4.5L19 7.5",
  more: "M5 12h.01M12 12h.01M19 12h.01",
} as const;

export type IconName = keyof typeof PATHS;

export default function Icon({ name, size = 20, strokeWidth = 2 }: { name: IconName; size?: number; strokeWidth?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  );
}

/** Category tile icon from the Splitwise parent category name; anything unknown is a tag. */
export function categoryIcon(parentName: string | undefined): IconName {
  switch (parentName) {
    case "Food and drink":
      return "food";
    case "Home":
      return "home";
    case "Transportation":
      return "car";
    case "Utilities":
      return "bolt";
    case "Entertainment":
      return "ticket";
    case "Life":
      return "heart";
    default:
      return "tag";
  }
}
