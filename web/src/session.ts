// Öğrenci oturumu yerel depoda tutulur (Faz 2'de gerçek giriş gelecek). Bozuk veri sessizce temizlenir.
export interface Profile { id: string; name: string; grade: number; active: boolean }

const KEY = "tymm.profile.v1";

export function loadProfile(storage: Storage = localStorage): Profile | null {
  try {
    const raw = storage.getItem(KEY);
    if (!raw) return null;
    const p = JSON.parse(raw) as Partial<Profile>;
    if (typeof p.id === "string" && typeof p.name === "string" && typeof p.grade === "number" && typeof p.active === "boolean") {
      return { id: p.id, name: p.name, grade: p.grade, active: p.active };
    }
  } catch {
    /* bozuk kayıt: aşağıda temizlenir */
  }
  storage.removeItem(KEY);
  return null;
}

export function saveProfile(p: Profile, storage: Storage = localStorage): void {
  storage.setItem(KEY, JSON.stringify(p));
}

export function clearProfile(storage: Storage = localStorage): void {
  storage.removeItem(KEY);
}
