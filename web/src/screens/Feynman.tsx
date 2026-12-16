import { useRef, useState, type FormEvent } from "react";
import { api, type FeynmanSession, type NodeInfo } from "../api";
import { href } from "../router";
import { ErrorBox, percent } from "../ui";

export function Feynman({ lid, node, nodes }: { lid: string; node: string | null; nodes: NodeInfo[] }) {
  const teachable = nodes.filter((n) => n.feynman);
  const [pick, setPick] = useState(node && teachable.some((n) => n.id === node) ? node : (teachable[0]?.id ?? ""));
  const [s, setS] = useState<FeynmanSession | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const since = useRef(performance.now());
  const nameOf = (id: string) => nodes.find((n) => n.id === id)?.ad ?? id;

  async function start() {
    setBusy(true);
    setError(null);
    try {
      setS(await api.feynmanStart(lid, pick));
      since.current = performance.now();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  async function send(e: FormEvent) {
    e.preventDefault();
    if (!s || busy || !text.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const ms = Math.min(Math.round(performance.now() - since.current), 3_600_000);
      setS(await api.feynmanTurn(lid, s.id, text.trim(), ms));
      setText("");
      since.current = performance.now();
    } catch (err) {
      setError(err);          // metin korunur: öğrenci yazdığını kaybetmez
    } finally {
      setBusy(false);
    }
  }

  if (!s) {
    return (
      <main className="narrow">
        <h1>Bana öğret 🎓</h1>
        <div className="card">
          <p>Bir konuyu, hiç bilmeyen bir arkadaşına anlatır gibi anlat. Ben meraklı bir öğrenci olacağım ve
            sorular soracağım. Anlatabildiğin konu kalıcı olur.</p>
          {teachable.length === 0 ? <p className="muted">Şu an anlatılabilecek konu yok.</p> : (
            <label>
              Konu
              <select value={pick} onChange={(e) => setPick(e.target.value)}>
                {teachable.map((n) => <option key={n.id} value={n.id}>{n.ad}</option>)}
              </select>
            </label>
          )}
          <ErrorBox error={error} />
          <button className="primary" type="button" disabled={busy || !pick} onClick={start}>Başla</button>
        </div>
      </main>
    );
  }

  const done = s.durum === "tamamlandi";
  const a = s.degerlendirme;
  return (
    <main>
      <h1>Bana öğret: {nameOf(s.node_id)}</h1>
      <ol className="chat" aria-live="polite">
        {s.turlar.map((t, i) => (
          <li key={i} className={`bubble ${t.rol === "ogrenci" ? "me" : "ai"}`}>
            <span className="sr-only">{t.rol === "ogrenci" ? "Sen:" : "Öğrenci:"}</span>{t.metin}
          </li>
        ))}
      </ol>
      {done && a ? (
        <section className={`card feedback ${a.gecti ? "ok" : "no"}`}>
          <h2>{a.gecti ? "Harika anlattın!" : "İyi bir başlangıç"}</h2>
          <p>Anlatım puanın {percent(a.toplam)}.{s.ustalik_bonusu > 0 && ` Ustalığına +${percent(s.ustalik_bonusu)} eklendi.`}</p>
          {a.bosluklar.length > 0 && (
            <>
              <p>Bir dahaki sefere şunları da ekleyebilirsin:</p>
              <ul>{a.bosluklar.map((g) => <li key={g.kod}>{g.ayrinti}</li>)}</ul>
            </>
          )}
          <a className="button" href={href({ name: "bugun" })}>Planıma dön</a>
        </section>
      ) : (
        <form className="card form" onSubmit={send}>
          <label>
            Anlatımın
            <textarea value={text} onChange={(e) => setText(e.target.value)} rows={5} maxLength={4000}
              placeholder="Örneğin: Önce paydaları eşitlerim, çünkü…" required />
          </label>
          <ErrorBox error={error} />
          <button className="primary" type="submit" disabled={busy || !text.trim()}>{busy ? "Gönderiliyor…" : "Gönder"}</button>
        </form>
      )}
    </main>
  );
}
