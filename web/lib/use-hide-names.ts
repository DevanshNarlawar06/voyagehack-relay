"use client";

import { useEffect, useState } from "react";

const KEY = "relay-hide-names";

/** Whether names stay hidden until someone is shortlisted. Kept per browser. */
export function useHideNames(): [boolean, (hide: boolean) => void] {
  const [hide, setHide] = useState(false);
  useEffect(() => {
    try {
      setHide(localStorage.getItem(KEY) === "1");
    } catch {
      // Storage can be blocked; the choice then lasts for this page.
    }
  }, []);
  return [
    hide,
    (next) => {
      setHide(next);
      try {
        localStorage.setItem(KEY, next ? "1" : "0");
      } catch {
        // See above.
      }
    },
  ];
}
