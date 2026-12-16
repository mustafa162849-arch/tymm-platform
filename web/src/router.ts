import { useEffect, useState } from "react";

// Karma (#) yönlendirme: sunucuda SPA geri dönüşü gerekmez, statik barındırmada çalışır.
export type Route =
  | { name: "bugun" }
  | { name: "soru" }
  | { name: "tani" }
  | { name: "feynman"; node: string | null }
  | { name: "ders"; node: string | null }
  | { name: "sos" }
  | { name: "deneme"; id: string | null }
  | { name: "ilerleme" }
  | { name: "eposta-dogrula"; token: string }
  | { name: "sifre-sifirla"; token: string };

export function parse(hash: string): Route {
  const [path = "", query = ""] = hash.replace(/^#\/?/, "").split("?");
  const q = new URLSearchParams(query);
  switch (path) {
    case "soru": return { name: "soru" };
    case "tani": return { name: "tani" };
    case "feynman": return { name: "feynman", node: q.get("dugum") };
    case "ders": return { name: "ders", node: q.get("dugum") };
    case "sos": return { name: "sos" };
    case "deneme": return { name: "deneme", id: q.get("id") };
    case "ilerleme": return { name: "ilerleme" };
    case "eposta-dogrula": return { name: "eposta-dogrula", token: q.get("t") ?? "" };
    case "sifre-sifirla": return { name: "sifre-sifirla", token: q.get("t") ?? "" };
    default: return { name: "bugun" };
  }
}

export function href(r: Route): string {
  if ((r.name === "ders" || r.name === "feynman") && r.node) return `#/${r.name}?dugum=${encodeURIComponent(r.node)}`;
  if (r.name === "deneme" && r.id) return `#/deneme?id=${encodeURIComponent(r.id)}`;
  if (r.name === "feynman" && r.node) return `#/feynman?dugum=${encodeURIComponent(r.node)}`;
  if (r.name === "eposta-dogrula" || r.name === "sifre-sifirla") return `#/${r.name}?t=${encodeURIComponent(r.token)}`;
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
