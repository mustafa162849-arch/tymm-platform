// Oturum yerel depoda tutulur. CSP (script-src 'self') XSS ile jeton çalınmasını zorlaştırır; jeton 12 saat geçerlidir.
import type { Account } from "./api";

export interface Stored { token: string; account: Account }

const KEY = "tymm.session.v2";
const ROLES = ["ogrenci", "veli", "ogretmen"];

export function loadSession(storage: Storage = localStorage): Stored | null {
  try {
    const raw = storage.getItem(KEY);
    if (!raw) return null;
    const s = JSON.parse(raw) as Partial<Stored>;
    const a = s.account;
    if (typeof s.token === "string" && a && typeof a.id === "string" && typeof a.ad === "string" && ROLES.includes(a.rol)) {
      return { token: s.token, account: a };
    }
  } catch {
    /* bozuk kayıt: aşağıda temizlenir */
  }
  storage.removeItem(KEY);
  return null;
}

export function saveSession(s: Stored, storage: Storage = localStorage): void {
  storage.setItem(KEY, JSON.stringify(s));
}

export function clearSession(storage: Storage = localStorage): void {
  storage.removeItem(KEY);
}
