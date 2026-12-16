import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api, type Sos as SosT } from "../api";
import { href } from "../router";
import { ErrorBox } from "../ui";

const POLL_MS = 5000;
const WHO: Record<string, string> = { ogrenci: "Sen", yz: "Yardımcı", ogretmen: "Öğretmen", sistem: "Sistem" };
const STEP: Record<string, string> = { dogru_yonde: "✅", cozuldu: "🎯", denk_degil: "⚠️", okunamadi: "❔" };

export function Sos({ lid }: { lid: string }) {
  const [s, setS] = useState<SosT | null>(null);
  const [question, setQuestion] = useState("");
  const [step, setStep] = useState("");
  const [note, setNote] = useState("");
  const [rewrite, setRewrite] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const live = useRef<SosT | null>(null);
  live.current = s;

  const call = useCallback(async (fn: () => Promise<SosT>, after?: () => void) => {
    setBusy(true);
    setError(null);
    try {
      setS(await fn());
      after?.();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }, []);

  // Kuyrukta veya öğretmendeyken yeni olaylar için yokla; sekme gizliyken yoklama yapılmaz.
  useEffect(() => {
    if (!s || (s.durum !== "kuyrukta" && s.durum !== "ogretmende")) return;
    const id = s.id;
    const t = setInterval(() => {
      if (document.hidden) return;
      api.sosGet(lid, id).then((n) => { if (live.current?.id === id) setS(n); }, () => { /* geçici hata: sonraki turda */ });
    }, POLL_MS);
    return () => clearInterval(t);
  }, [lid, s?.id, s?.durum]);

  if (!s) {
    return (
      <main className="narrow">
        <h1>SOS: takıldım 🆘</h1>
        <form className="card form" onSubmit={(e: FormEvent) => {
          e.preventDefault();
          if (question.trim()) void call(() => api.sosOpen(lid, question.trim()));
        }}>
          <label>
            Soruyu yaz
            <textarea value={question} onChange={(e) => setQuestion(e.target.value)} rows={3} maxLength={2000}
              placeholder="Örn: 3x + 5 = 20" required />
          </label>
          <p className="fine">Cevabı söylemeyiz; adım adım ipucu veririz. Gerekirse nöbetçi öğretmene bağlarız.</p>
          <ErrorBox error={error} />
          <button className="primary" type="submit" disabled={busy || !question.trim()}>Yardım iste</button>
        </form>
      </main>
    );
  }

  const closed = s.durum === "kapandi";
  return (
    <main>
      <h1>SOS</h1>
      <ol className="chat" aria-live="polite">
        {s.olaylar.map((e, i) => (
          <li key={i} className={`bubble ${e.kimden === "ogrenci" ? "me" : "ai"}`}>
            <span className="who">{WHO[e.kimden] ?? e.kimden}</span>
            {e.tur === "adim" && typeof e["sonuc"] === "string" && <span aria-hidden="true">{STEP[e["sonuc"]] ?? ""} </span>}
            {e.metin}
          </li>
        ))}
      </ol>
      {s.adim && <p className="card soft" role="status">{s.adim.mesaj}</p>}
      {s.oneri && <p className="card soft" role="status">{s.oneri}</p>}
      {s.durum === "kuyrukta" && (
        <p className="card soft" role="status">
          {s.kuyruk?.sira ? `Sıradasın: ${s.kuyruk.sira}. ` : ""}{s.kuyruk?.mesaj ?? "Bir öğretmen birazdan bağlanacak."}
        </p>
      )}
      <ErrorBox error={error} />

      {!closed && (
        <div className="stack">
          {s.durum === "yz" && (
            <>
              <button type="button" disabled={busy} onClick={() => void call(() => api.sosHint(lid, s.id))}>
                İpucu al ({s.ipucu_sayisi}/3)
              </button>
              <form className="row" onSubmit={(e: FormEvent) => {
                e.preventDefault();
                if (step.trim()) void call(() => api.sosStep(lid, s.id, step.trim()), () => setStep(""));
              }}>
                <label className="grow">
                  <span className="sr-only">Adımın</span>
                  <input value={step} onChange={(e) => setStep(e.target.value)} placeholder="Adımını yaz: 3x = 15"
                    maxLength={2000} />
                </label>
                <button type="submit" disabled={busy || !step.trim()}>Kontrol et</button>
              </form>
              <button type="button" className="secondary" disabled={busy}
                onClick={() => void call(() => api.sosEscalate(lid, s.id))}>Öğretmene bağlan</button>
            </>
          )}
          {s.durum === "ogretmende" && (
            <form className="row" onSubmit={(e: FormEvent) => {
              e.preventDefault();
              if (note.trim()) void call(() => api.sosBoard(lid, s.id, note.trim()), () => setNote(""));
            }}>
              <label className="grow">
                <span className="sr-only">Tahtaya yaz</span>
                <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Tahtaya yaz" maxLength={2000} />
              </label>
              <button type="submit" disabled={busy || !note.trim()}>Gönder</button>
            </form>
          )}
          <form className="card form" onSubmit={(e: FormEvent) => {
            e.preventDefault();
            void call(() => api.sosClose(lid, s.id, rewrite.trim() || null));
          }}>
            <label>
              Anladıysan çözümü kendi cümlelerinle yaz (isteğe bağlı)
              <textarea value={rewrite} onChange={(e) => setRewrite(e.target.value)} rows={2} maxLength={4000} />
            </label>
            <button type="submit" disabled={busy}>Bitir</button>
          </form>
        </div>
      )}

      {closed && (
        <section className="card feedback ok">
          <h2>Oturum kapandı</h2>
          {s.ikiz_soru ? <p>Pekiştirmek için benzer bir soru hazır: <em>{s.ikiz_soru.stem}</em></p> : null}
          {s.ogretmen && s.olaylar.every((e) => e.tur !== "puan") && (
            <div className="row" role="group" aria-label="Öğretmeni puanla">
              {[1, 2, 3, 4, 5].map((n) => (
                <button key={n} type="button" disabled={busy} aria-label={`${n} yıldız`}
                  onClick={() => void call(() => api.sosRate(lid, s.id, n))}>{"★".repeat(n)}</button>
              ))}
            </div>
          )}
          <div className="row">
            <a className="button" href={href({ name: "soru" })}>Soru çöz</a>
            <button type="button" className="link" onClick={() => { setS(null); setQuestion(""); setRewrite(""); }}>Yeni SOS</button>
          </div>
        </section>
      )}
    </main>
  );
}
