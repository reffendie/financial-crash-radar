import { useEffect, useState } from "react";

export type Route = { page: "dashboard" } | { page: "fed" } | { page: "help"; section: string | null };

/** Tiny hash router: "" → dashboard, "#/fed" → Inflation & Fed, "#/help[/<key>]" → help. */
function parse(hash: string): Route {
  if (/^#\/fed\/?$/.test(hash)) return { page: "fed" };
  const m = hash.match(/^#\/help(?:\/([\w-]+))?\/?$/);
  return m ? { page: "help", section: m[1] ?? null } : { page: "dashboard" };
}

export function useHashRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parse(window.location.hash));
  useEffect(() => {
    const onChange = () => setRoute(parse(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}

export const helpHref = (key?: string) => (key ? `#/help/${key}` : "#/help");

/** Close help: drop the hash entirely (no trailing "#") and notify listeners. */
export function closeHelp() {
  history.pushState(null, "", window.location.pathname + window.location.search);
  window.dispatchEvent(new HashChangeEvent("hashchange"));
}
