// Tipli API istemcisi. Tüm çağrılar tek noktadan geçer: zaman aşımı, ağ hatası ve sunucu hatası
// kullanıcıya gösterilebilir Türkçe bir ApiError'a dönüşür.

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

const TIMEOUT_MS = 15_000;

function detailOf(body: unknown): string | null {
  if (body && typeof body === "object" && "detail" in body) {
    const d = (body as { detail: unknown }).detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d)) return "Gönderilen bilgi geçersiz.";
  }
  return null;
}

export async function request<T>(method: "GET" | "POST", path: string, body?: unknown): Promise<T> {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), TIMEOUT_MS);
  let resp: Response;
  try {
    const init: RequestInit = { method, signal: ctl.signal, headers: { Accept: "application/json" } };
    if (body !== undefined) {
      init.body = JSON.stringify(body);
      init.headers = { ...init.headers, "Content-Type": "application/json" };
    }
    resp = await fetch(path, init);
  } catch (e) {
    const aborted = e instanceof DOMException && e.name === "AbortError";
    throw new ApiError(0, aborted ? "Sunucu yanıt vermedi. Biraz sonra tekrar dene." : "Bağlantı yok. İnternetini kontrol et.");
  } finally {
    clearTimeout(timer);
  }
  let parsed: unknown = null;
  const text = await resp.text();
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = null;
    }
  }
  if (!resp.ok) {
    throw new ApiError(resp.status, detailOf(parsed) ?? `Beklenmeyen hata (${resp.status}).`);
  }
  return parsed as T;
}

// ---------------- tipler (sunucu yanıtlarıyla birebir) ----------------
export interface NodeInfo { id: string; ad: string; sinif: number | null; feynman: boolean }
export interface NewLearner { id: string; status: "aktif" | "beklemede"; veli_onayi_gerekli: boolean }
export interface Question { item_id: string; stem: string; options: string[]; kaynak?: "odev" | "uyarlanabilir"; odev_id?: string }
export interface AttemptResult {
  correct: boolean;
  p_known: number;
  next_review: string;
  misconception?: string | null;
  misconception_text?: string | null;
  remediation?: string[];
}
export interface PlanTask { tur: string; dugum: string | null; dk: number; neden: string }
export interface Plan {
  kapasite_dk: number;
  not: string;
  gorevler: PlanTask[];
  ertelenen: number;
  yeniden_baslat?: { tur: string; dk: number; neden: string };
}
export interface ProgressRow { dugum: string; ad: string; durum: string; etiket: string; p: number | null }
export interface AssignmentRow {
  id: string; dugum: string; ad: string; son_gun: string; durum: string; cozulen: number; dogru: number; toplam: number;
}
export interface DiagResultRow { dugum: string; ad: string; durum: string; etiket: string; p: number; madde: number; neden: string }
export interface PathStep { node_id: string; name: string; p: number; kind: "temel" | "hedef"; message: string }
export interface Diagnostic {
  id: string;
  durum: "devam" | "duraklatildi" | "tamamlandi";
  madde_sayisi: number;
  aktif_sure_ms: number;
  soru: Question | null;
  sonuc?: DiagResultRow[];
  yanilgi_profili?: Record<string, number>;
  ogrenme_yolu?: Record<string, PathStep[]>;
}
export interface FeynmanSession {
  id: string;
  node_id: string;
  durum: "acik" | "tamamlandi" | "terk";
  ustalik_bonusu: number;
  turlar: { rol: string; metin: string }[];
  degerlendirme: null | { toplam: number; gecti: boolean; sorular: string[]; bosluklar: { tur: string; kod: string; ayrinti: string }[] };
}
export interface SosEvent { tur: string; kimden: string; metin: string; [k: string]: unknown }
export interface Sos {
  id: string;
  durum: "yz" | "kuyrukta" | "ogretmende" | "kapandi";
  dugum: string | null;
  ipucu_sayisi: number;
  ogretmen: string | null;
  oda: string | null;
  olaylar: SosEvent[];
  kuyruk?: { sira: number | null; tahmini_bekleme_sn: number | null; mesaj: string | null };
  ipucu?: { seviye: number; metin: string } | null;
  oneri?: string;
  adim?: { sonuc: string; mesaj: string; yanilgi: string | null };
  ikiz_soru?: Question | null;
}

const L = (lid: string) => `/learners/${encodeURIComponent(lid)}`;

export const api = {
  nodes: () => request<NodeInfo[]>("GET", "/curriculum/nodes"),
  createLearner: (name: string, grade: number, birth_year: number) =>
    request<NewLearner>("POST", "/learners", { name, grade, birth_year }),
  approveGuardian: (lid: string) => request<{ status: string; veli_id: string }>("POST", `${L(lid)}/guardian-approval`),
  plan: (lid: string, minutes: number) => request<Plan>("GET", `${L(lid)}/plan/today?minutes=${minutes}`),
  nextItem: (lid: string) => request<Question>("GET", `${L(lid)}/next-item`),
  attempt: (lid: string, item_id: string, chosen_index: number, duration_ms: number) =>
    request<AttemptResult>("POST", `${L(lid)}/attempts`, { item_id, chosen_index, duration_ms }),
  progress: (lid: string) => request<ProgressRow[]>("GET", `${L(lid)}/progress`),
  assignments: (lid: string) => request<AssignmentRow[]>("GET", `${L(lid)}/assignments`),
  diagCurrent: (lid: string) => request<Diagnostic | null>("GET", `${L(lid)}/diagnostics-current`),
  diagStart: (lid: string) => request<Diagnostic>("POST", `${L(lid)}/diagnostics`),
  diagAnswer: (lid: string, did: string, item_id: string, chosen_index: number, duration_ms: number) =>
    request<Diagnostic>("POST", `${L(lid)}/diagnostics/${encodeURIComponent(did)}/answers`, { item_id, chosen_index, duration_ms }),
  diagPause: (lid: string, did: string) =>
    request<{ durum: string; mesaj: string }>("POST", `${L(lid)}/diagnostics/${encodeURIComponent(did)}/pause`),
  feynmanStart: (lid: string, node_id: string) => request<FeynmanSession>("POST", `${L(lid)}/feynman`, { node_id }),
  feynmanTurn: (lid: string, sid: string, text: string, duration_ms: number) =>
    request<FeynmanSession>("POST", `${L(lid)}/feynman/${encodeURIComponent(sid)}/turns`, { text, duration_ms }),
  sosOpen: (lid: string, text: string) => request<Sos>("POST", `${L(lid)}/sos`, { text }),
  sosGet: (lid: string, sid: string) => request<Sos>("GET", `${L(lid)}/sos/${encodeURIComponent(sid)}`),
  sosHint: (lid: string, sid: string) => request<Sos>("POST", `${L(lid)}/sos/${encodeURIComponent(sid)}/hint`),
  sosStep: (lid: string, sid: string, text: string) =>
    request<Sos>("POST", `${L(lid)}/sos/${encodeURIComponent(sid)}/step`, { text }),
  sosEscalate: (lid: string, sid: string) => request<Sos>("POST", `${L(lid)}/sos/${encodeURIComponent(sid)}/escalate`),
  sosBoard: (lid: string, sid: string, text: string) =>
    request<Sos>("POST", `${L(lid)}/sos/${encodeURIComponent(sid)}/board`, { text }),
  sosRate: (lid: string, sid: string, stars: number) =>
    request<Sos>("POST", `${L(lid)}/sos/${encodeURIComponent(sid)}/rate`, { stars }),
  sosClose: (lid: string, sid: string, rewrite: string | null) =>
    request<Sos>("POST", `${L(lid)}/sos/${encodeURIComponent(sid)}/close`, { rewrite }),
};
