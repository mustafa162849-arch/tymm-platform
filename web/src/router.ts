import { useEffect, useState } from "react";

// Karma (#) yönlendirme: sunucuda SPA geri dönüşü gerekmez, statik barındırmada çalışır.
export type Route =
  | { name: "bugun" }
  | { name: "soru" }
  | { name: "tani" }
  | { name: "feynman"; node: string | null }
  | { name: "sos" }
  | { name: "ilerleme" };

export function parse(hash: string): Route {
  const [path = "", query = ""] = hash.replace(/^#\/?/, "").split("?");
  const q = new URLSearchParams(query);
  switch (path) {
    case "soru": return { name: "soru" };
    case "tani": return { name: "tani" };
    case "feynman": return { name: "feynman", node: q.get("dugum") };
    case "sos": return { name: "sos" };
    case "ilerleme": return { name: "ilerleme" };
    default: return { name: "bugun" };
  }
}

export function href(r: Route): string {
  if (r.name === "feynman" && r.node) return `#/feynman?dugum=${encodeURIComponent(r.node)}`;
  return `#/${r.name}`;
}

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parse(window.location.hash));
  useEffect(() => {
    const on = () => setRoute(parse(window.location.hash));
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}
