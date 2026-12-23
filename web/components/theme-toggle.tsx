"use client";

import { Moon, Sun } from "lucide-react";
import { useEffect, useState } from "react";

// Dark is the default. The choice is per browser; `THEME_SCRIPT` applies it before first paint.
const KEY = "relay-theme";

export const THEME_SCRIPT = `(function(){var l=false;try{l=localStorage.getItem("${KEY}")==="light"}catch(e){}if(!l)document.documentElement.classList.add("dark")})()`;

function apply(dark: boolean) {
  document.documentElement.classList.toggle("dark", dark);
}

/** Switches the console between the light and dark themes and remembers the choice. */
export function ThemeToggle({ className, showLabel = false }: { className?: string; showLabel?: boolean }) {
  const [dark, setDark] = useState(true);

  useEffect(() => {
    setDark(document.documentElement.classList.contains("dark"));
  }, []);

  const toggle = () => {
    const next = !dark;
    setDark(next);
    apply(next);
    try {
      localStorage.setItem(KEY, next ? "dark" : "light");
    } catch {
      // Storage can be blocked; the theme still changes for this page view.
    }
  };

  const label = dark ? "Switch to light mode" : "Switch to dark mode";
  return (
    <button type="button" onClick={toggle} aria-label={label} title={label} className={className}>
      {dark ? <Sun className="size-[18px]" aria-hidden /> : <Moon className="size-[18px]" aria-hidden />}
      {showLabel && (dark ? "Light mode" : "Dark mode")}
    </button>
  );
}
