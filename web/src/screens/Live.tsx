import { useState, type FormEvent } from "react";
import { api, type LiveLessonRow } from "../api";
import { ErrorBox, Loading, useAsync } from "../ui";

const DURUM: Record<LiveLessonRow["durum"], string> = {
  planli: "planlandı", acik: "şimdi açık", bitti: "bitti", iptal: "iptal edildi",
};

export function lessonTime(iso: string): string {
  return new Date(iso).toLocaleString("tr-TR", { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
}

/** Derse giriş: adresi sunucu yalnız pencere açıkken verir; açılır pencere engellenirse bağlantı gösterilir. */
function JoinButton({ join, label }: { join: () => Promise<{ url: string }>; label: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  async function go() {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const r = await join();
      setUrl(r.url);
      window.open(r.url, "_blank", "noopener,noreferrer");
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <button className="primary" type="button" disabled={busy} onClick={go}>{label}</button>
      {url && <a href={url} target="_blank" rel="noopener noreferrer">Pencere açılmadıysa buraya tıkla</a>}
      <ErrorBox error={error} />
    </>
  );
}

/** Öğrencinin yaklaşan canlı dersleri (Bugün ekranında). */
export function StudentLessons({ lid }: { lid: string }) {
  const q = useAsync(() => api.lessons(lid), [lid]);
  if (q.loading || !q.data || q.data.length === 0) return null;
  return (
    <section className="card accent" aria-label="Canlı dersler">
      <h2>Canlı ders</h2>
      <ul className="plain">
        {q.data.slice(0, 3).map((x) => (
          <li key={x.id}>
            <strong>{x.baslik}</strong> · {lessonTime(x.baslangic)} · {x.sure_dk} dk
            <span className={`badge${x.durum === "acik" ? "" : " warn"}`}>{DURUM[x.durum]}</span>
            {x.durum === "acik" && <JoinButton join={() => api.joinLesson(lid, x.id)} label="Derse katıl" />}
            {x.durum === "planli" && <p className="fine">Ders başlamadan 10 dakika önce buradan katılabilirsin.</p>}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Öğretmen: ders planla, derse gir, iptal et, yoklamayı gör. */
export function TeacherLessons({ cid }: { cid: string }) {
  const q = useAsync(() => api.classLessons(cid), [cid]);
  const [title, setTitle] = useState("");
  const [when, setWhen] = useState("");
  const [dur, setDur] = useState(40);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function create(e: FormEvent) {
    e.preventDefault();
    if (busy || !title.trim() || !when) return;
    setBusy(true);
    setError(null);
    try {
      await api.createLesson(cid, title.trim(), new Date(when).toISOString(), dur);
      setTitle("");
      q.reload();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }
  async function cancel(id: string) {
    setError(null);
    try { await api.cancelLesson(cid, id); q.reload(); } catch (err) { setError(err); }
  }

  return (
    <>
      <form className="card form" onSubmit={create}>
        <h2>Canlı ders planla</h2>
        <label>Konu<input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={120} required placeholder="Denklemlere giriş" /></label>
        <label>Başlangıç<input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} required /></label>
        <label>
          Süre
          <select value={dur} onChange={(e) => setDur(Number(e.target.value))}>
            {[30, 40, 60, 90].map((m) => <option key={m} value={m}>{m} dk</option>)}
          </select>
        </label>
        <ErrorBox error={error} />
        <button className="primary" type="submit" disabled={busy || !title.trim() || !when}>Dersi planla</button>
      </form>
      <h2>Canlı dersler</h2>
      {q.loading && <Loading />}
      <ErrorBox error={q.error} onRetry={q.reload} />
      {q.data && q.data.length === 0 && <p className="muted">Planlı ders yok.</p>}
      <ul className="plain">
        {(q.data ?? []).map((x) => (
          <li key={x.id} className="card">
            <strong>{x.baslik}</strong> <span className="muted">· {lessonTime(x.baslangic)} · {x.sure_dk} dk · {DURUM[x.durum]}</span>
            <p>{x.katilan ?? 0}/{x.hedef ?? 0} öğrenci katıldı</p>
            {x.durum === "acik" && <JoinButton join={() => api.teacherJoinLesson(cid, x.id)} label="Derse gir" />}
            {(x.durum === "planli" || x.durum === "acik") && (
              <button type="button" className="link" onClick={() => cancel(x.id)}>İptal et</button>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}
