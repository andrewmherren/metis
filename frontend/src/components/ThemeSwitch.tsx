import { useEffect, useState } from "react";

import { useAccount } from "../account";
import "../styles/theme-switch.css";

/** Lower corner, on every page: flip between light and dark (the account menu has more). */
export default function ThemeSwitch() {
  const account = useAccount();
  const [dark, setDark] = useState(isDark);

  // Follow changes made elsewhere (account settings, the device's own setting).
  useEffect(() => {
    const observer = new MutationObserver(() => setDark(isDark()));
    observer.observe(document.documentElement, { attributeFilter: ["data-theme"] });
    return () => observer.disconnect();
  }, []);

  return (
    <button
      type="button"
      className="theme-switch"
      onClick={() => account.saveSettings({ theme: dark ? "light" : "dark" })}
      aria-label={dark ? "Switch to light mode" : "Switch to dark mode"}
      title={dark ? "Switch to light mode" : "Switch to dark mode"}
    >
      {dark ? "☀" : "☾"}
    </button>
  );
}

function isDark(): boolean {
  return document.documentElement.dataset.theme === "dark";
}
