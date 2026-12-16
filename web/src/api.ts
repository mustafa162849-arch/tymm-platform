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

let token: string | null = null;
let onUnauthorized: (() => void) | null = null;
export function setToken(t: string | null): void { token = t; }
export function setUnauthorizedHandler(fn: (() => void) | null): void { onUnauthorized = fn; }

function detailOf(body: unknown): string | null {
  if (body && typeof body === "object" && "detail" in body) {
    const d = (body as { detail: unknown }).detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d)) return "Gönderilen bilgi geçersiz.";
  }
  return null;
}

export async function request<T>(method: "GET" | "POST" | "DELETE", path: string, body?: unknown): Promise<T> {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), TIMEOUT_MS);
  let resp: Response;
  try {
    const headers: Record<string, string> = { Accept: "application/json" };
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const init: RequestInit = { method, signal: ctl.signal, headers };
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
    if (resp.status === 401 && token && !path.startsWith("/auth/login")) onUnauthorized?.();   // oturum bitti
    throw new ApiError(resp.status, detailOf(parsed) ?? `Beklenmeyen hata (${resp.status}).`);
  }
  return parsed as T;
}

// ---------------- tipler (sunucu yanıtlarıyla birebir) ----------------
export type Role = "ogrenci" | "veli" | "ogretmen";
export interface Account { id: string; rol: Role; ad: string; sinif?: number; aktif?: boolean; eposta_dogrulandi?: boolean }
export interface Login { token: string; hesap: Account }
export interface Child { id: string; ad: string; sinif: number }
export interface WeeklyCard { tur: string; baslik: string; metin: string; eylem: string }
export interface Weekly {
  ogrenci: { id: string; ad: string; sinif: number };
  ozet: string;
  calisma: { gun: number; etkin_dk: number; gecen_hafta_dk: number; degisim_dk: number; soru: number; dogru: number };
  konular: { dugum: string; ad: string; durum: string; etiket: string; p: number | null; haftalik_degisim: number | null }[];
  verimli_saat: string | null;
  kartlar: WeeklyCard[];
}
export interface Classroom { id: string; ad: string; ogretmen: string; sinif: number; ogrenciler: string[] }
export interface HeatCol { dugum: string; ad: string; dagilim: Record<string, number>; ortalama_p: number | null }
export interface HeatRow { ogrenci_id: string; ad: string; hucreler: Record<string, { p: number | null; durum: string }> }
export interface Heatmap { sutunlar: HeatCol[]; satirlar: HeatRow[] }
export interface ClassMisconception { yanilgi: string; aciklama: string; dugum: string; ogrenci: number; toplam: number; oneri: string }
export interface ClassAssignment {
  id: string; dugum: string; ad: string; son_gun: string; sorular: string[];
  ilerleme: { ogrenci_id: string; ad: string; cozulen: number; dogru: number; toplam: number; durum: string }[];
  tamamlayan: number; hedef: number;
}
export interface NodeInfo { id: string; ad: string; sinif: number | null; feynman: boolean; ders: boolean; taslak: boolean }
export interface VideoSummary { node_id: string; ad: string; sinif: number | null; baslik: string; sahne: number }
export interface Beat { narration: string; equation?: string | null }
export interface LessonSummary { kural: string; ornek: string; adimlar: string[]; cevap: string; sik_hatalar: string[]; ipucu: string; stratejiler: string[] }
export interface VideoLesson {
  node_id: string; title: string; ad: string; sinif: number | null; taslak: boolean; beats: Beat[];
  ozet?: LessonSummary; kontrol?: string[];
}
export interface NewLearner { id: string; status: "aktif" | "beklemede"; veli_onayi_gerekli: boolean }
export type Difficulty = "temel" | "orta" | "ileri";
export interface Question {
  item_id: string; stem: string; options: string[]; kaynak?: "odev" | "uyarlanabilir" | "ders"; odev_id?: string;
  dugum?: string; zorluk?: Difficulty; yeni_nesil?: boolean; ipucu_sayisi?: number;
}
export interface SolutionStep { metin: string; once: string; sonra: string; baglam: boolean }
export interface Solution { strateji: string; ad: string; adimlar: SolutionStep[] }
export interface OptionWhy { metin: string; dogru: boolean; secilen: boolean; neden: string; yanilgi: string | null }
export interface Explanation {
  dogru_index: number; dogru_metin: string; zorluk: Difficulty; cozumler: Solution[]; siklar: OptionWhy[];
  video: { node_id: string; title: string; beats: Beat[] };
}
export interface Hint { seviye: number; toplam: number; metin: string }
export interface AttemptResult {
  correct: boolean;
  p_known: number;
  next_review: string;
  misconception?: string | null;
  misconception_text?: string | null;
  remediation?: string[];
  cozum?: Explanation;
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

export type ExamKind = "lgs" | "konu" | "yanlis";
export interface ExamTally { soru: number; dogru: number; yanlis: number; bos: number; net: number; basari: number; ort_sure_ms: number }
export interface ExamSummary extends Partial<ExamTally> {
  id: string; tur: ExamKind; baslik: string; durum: "devam" | "tamamlandi" | "iptal"; soru_sayisi: number;
  baslangic: string; bitis: string | null;
}
export interface ExamHome {
  acik: ExamSummary | null; gecmis: ExamSummary[]; ucretsiz_kalan: number | null;
  bicimler: {
    lgs: { soru: number; dakika: number; sinif: number };
    konu: { en_az: number; en_cok: number; konu_en_cok: number; soru_basi_sn: number };
    net_kurali: string;
  };
}
export interface ExamQuestion {
  sira: number; item_id: string; stem: string; options: string[]; dugum: string; zorluk: Difficulty; yeni_nesil: boolean;
  secilen: number | null; isaretli: boolean; sure_ms: number;
  dogru_index?: number; durum?: "dogru" | "yanlis" | "bos"; cozum?: Explanation;
}
export interface ExamNodeRow extends ExamTally { dugum: string; ad: string }
export interface ExamPlanRow {
  dugum: string; ad: string; ustalik: number | null; ders: boolean; once: { dugum: string; ad: string }[];
  sonraki_tekrar: string | null;
}
export interface ExamReport extends ExamTally {
  sure_ms: number; konular: ExamNodeRow[]; zorluk: Record<string, ExamTally>;
  yanilgilar: { kod: string; sayi: number; metin: string | null }[]; zayif: string[]; calisma_plani: ExamPlanRow[];
}
export interface Exam {
  id: string; tur: ExamKind; baslik: string; durum: "devam" | "tamamlandi"; sure_ms: number | null; kalan_ms: number | null;
  baslangic: string; bitis_nedeni: "teslim" | "sure" | null; cevaplanan: number; sorular: ExamQuestion[]; sonuc?: ExamReport;
}
export interface ExamStart { tur: ExamKind; dugumler?: string[]; soru_sayisi?: number; sureli?: boolean; kaynak_sinav?: string }
export interface ExamAnswer { sira: number; secilen: number | null; isaretli: boolean; kalan_ms: number | null; cevaplanan: number }

const L = (lid: string) => `/learners/${encodeURIComponent(lid)}`;

export type LiveLessonRow = {
  id: string; sinif_id: string; baslik: string; baslangic: string; sure_dk: number;
  durum: "planli" | "acik" | "bitti" | "iptal"; katildi?: boolean; katilan?: number; hedef?: number;
};

export type PlansInfo = {
  planlar: { kod: string; ad: string; tutar_tl: string; gun: number }[];
  odeme_hazir: boolean; test_modu: boolean; ucretsiz_gunluk_soru: number | null;
};
export type Entitlement = { aktif: boolean; bitis: string | null };

const C = (cid: string) => `/classrooms/${encodeURIComponent(cid)}`;
const G = (gid: string) => `/guardians/${encodeURIComponent(gid)}`;

export const api = {
  register: (b: { role: Role; email: string; password: string; name: string; grade?: number; birth_year?: number; invite?: string }) =>
    request<Login>("POST", "/auth/register", b),
  login: (email: string, password: string) => request<Login>("POST", "/auth/login", { email, password }),
  me: () => request<Account>("GET", "/auth/me"),
  verifySend: () => request<{ dogrulandi: boolean; mesaj?: string }>("POST", "/auth/verify-email/send"),
  verifyConfirm: (token: string) => request<{ dogrulandi: boolean }>("POST", "/auth/verify-email", { token }),
  resetRequest: (email: string) => request<{ mesaj: string }>("POST", "/auth/password-reset/request", { email }),
  resetConfirm: (token: string, password: string) =>
    request<{ tamam: boolean }>("POST", "/auth/password-reset/confirm", { token, password }),
  logoutAll: () => request<{ tamam: boolean }>("POST", "/auth/logout-all"),
  guardianCode: (lid: string) => request<{ kod: string; gun: number }>("GET", `${L(lid)}/guardian-code`),
  joinClass: (lid: string, code: string) =>
    request<{ sinif: { id: string; ad: string; ogretmen: string } }>("POST", `${L(lid)}/classrooms/join`, { code }),
  children: (gid: string) => request<Child[]>("GET", `${G(gid)}/children`),
  linkChild: (gid: string, code: string) => request<{ ogrenci: Child }>("POST", `${G(gid)}/link`, { code }),
  weekly: (gid: string, lid: string) => request<Weekly>("GET", `${G(gid)}/children/${encodeURIComponent(lid)}/weekly`),
  classes: () => request<Classroom[]>("GET", "/classrooms"),
  createClass: (name: string, teacher_name: string, grade: number) =>
    request<Classroom>("POST", "/classrooms", { name, teacher_name, grade }),
  classJoinCode: (cid: string) => request<{ kod: string; gun: number }>("GET", `${C(cid)}/join-code`),
  heatmap: (cid: string) => request<Heatmap>("GET", `${C(cid)}/heatmap`),
  classMisconceptions: (cid: string) => request<ClassMisconception[]>("GET", `${C(cid)}/misconceptions`),
  classAssignments: (cid: string) => request<ClassAssignment[]>("GET", `${C(cid)}/assignments`),
  createAssignment: (cid: string, node_id: string, due: string, n_items: number) =>
    request<{ ogrenciler: string[] }>("POST", `${C(cid)}/assignments`, { node_id, due, n_items }),
  classLessons: (cid: string) => request<LiveLessonRow[]>("GET", `${C(cid)}/live-lessons`),
  createLesson: (cid: string, title: string, starts_at: string, duration_min: number) =>
    request<LiveLessonRow>("POST", `${C(cid)}/live-lessons`, { title, starts_at, duration_min }),
  cancelLesson: (cid: string, id: string) => request<LiveLessonRow>("DELETE", `${C(cid)}/live-lessons/${encodeURIComponent(id)}`),
  teacherJoinLesson: (cid: string, id: string) =>
    request<{ url: string }>("POST", `${C(cid)}/live-lessons/${encodeURIComponent(id)}/join`),
  lessons: (lid: string) => request<LiveLessonRow[]>("GET", `${L(lid)}/live-lessons`),
  joinLesson: (lid: string, id: string) =>
    request<{ url: string }>("POST", `${L(lid)}/live-lessons/${encodeURIComponent(id)}/join`),
  plans: () => request<PlansInfo>("GET", "/plans"),
  childEntitlement: (gid: string, lid: string) =>
    request<Entitlement>("GET", `${G(gid)}/children/${encodeURIComponent(lid)}/entitlement`),
  checkout: (gid: string, learner_id: string, plan_code: string, phone: string, address: string) =>
    request<{ odeme_adresi: string }>("POST", `${G(gid)}/checkout`, { learner_id, plan_code, phone, address }),
  nodes: () => request<NodeInfo[]>("GET", "/curriculum/nodes"),
  videos: () => request<VideoSummary[]>("GET", "/lessons"),
  video: (node: string) => request<VideoLesson>("GET", `/lessons/${encodeURIComponent(node)}`),
  plan: (lid: string, minutes: number) => request<Plan>("GET", `${L(lid)}/plan/today?minutes=${minutes}`),
  nextItem: (lid: string) => request<Question>("GET", `${L(lid)}/next-item`),
  attempt: (lid: string, item_id: string, chosen_index: number, duration_ms: number, hints_used = 0) =>
    request<AttemptResult>("POST", `${L(lid)}/attempts`, { item_id, chosen_index, duration_ms, hints_used }),
  item: (lid: string, item_id: string) => request<Question>("GET", `${L(lid)}/items/${encodeURIComponent(item_id)}`),
  hint: (lid: string, item_id: string, level: number) =>
    request<Hint>("GET", `${L(lid)}/items/${encodeURIComponent(item_id)}/hints/${level}`),
  progress: (lid: string) => request<ProgressRow[]>("GET", `${L(lid)}/progress`),
  assignments: (lid: string) => request<AssignmentRow[]>("GET", `${L(lid)}/assignments`),
  diagCurrent: (lid: string) => request<Diagnostic | null>("GET", `${L(lid)}/diagnostics-current`),
  diagStart: (lid: string) => request<Diagnostic>("POST", `${L(lid)}/diagnostics`),
  diagAnswer: (lid: string, did: string, item_id: string, chosen_index: number, duration_ms: number) =>
    request<Diagnostic>("POST", `${L(lid)}/diagnostics/${encodeURIComponent(did)}/answers`, { item_id, chosen_index, duration_ms }),
  diagPause: (lid: string, did: string) =>
    request<{ durum: string; mesaj: string }>("POST", `${L(lid)}/diagnostics/${encodeURIComponent(did)}/pause`),
  exams: (lid: string) => request<ExamHome>("GET", `${L(lid)}/exams`),
  examStart: (lid: string, b: ExamStart) => request<Exam>("POST", `${L(lid)}/exams`, b),
  exam: (lid: string, eid: string) => request<Exam>("GET", `${L(lid)}/exams/${encodeURIComponent(eid)}`),
  examAnswer: (lid: string, eid: string, b: { sira: number; chosen_index: number | null; isaretli?: boolean; sure_ms: number }) =>
    request<ExamAnswer>("POST", `${L(lid)}/exams/${encodeURIComponent(eid)}/answers`, b),
  examSubmit: (lid: string, eid: string) => request<Exam>("POST", `${L(lid)}/exams/${encodeURIComponent(eid)}/submit`),
  examCancel: (lid: string, eid: string) => request<{ durum: string }>("POST", `${L(lid)}/exams/${encodeURIComponent(eid)}/cancel`),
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
