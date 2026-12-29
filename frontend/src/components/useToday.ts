import { useEffect, useState } from "react";

import { localToday } from "../lib/dates";

const LOOK_MS = 60_000;

/** The date where this device is, also after midnight or a flight while the page stays open (081). */
export function useToday(): string {
  const [today, setToday] = useState(() => localToday());
  useEffect(() => {
    const look = () => setToday(localToday());
    const timer = setInterval(look, LOOK_MS);
    // A phone stops timers of an app in the background.
    document.addEventListener("visibilitychange", look);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", look);
    };
  }, []);
  return today;
}
