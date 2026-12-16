import { useEffect, useState } from "react";
import { api, type Difficulty, type Explanation, type Question } from "./api";
import { Player, pretty } from "./screens/Lesson";

export const LEVEL_TR: Record<Difficulty, string> = { temel: "Temel", orta: "Orta", ileri: "Yeni nesil" };

/** Zorluk ve yeni nesil rozetleri. */
export function QuestionMeta({ q }: { q: Question }) {
  if (!q.zorluk) return null;
  return (
    <p className="meta" aria-label="Soru bilgisi">
      <span className={`badge level-${q.zorluk}`}>{LEVEL_TR[q.zorluk]}</span>
      {q.yeni_nesil && <span className="badge soft">Gereksiz veri içerir: önce gerekli bilgiyi seç</span>}
    </p>
  );
}

/** Kademeli ipucu: her basışta bir sonraki ipucu; hiçbiri cevabı söylemez. Kullanılan ipucu ustalığa yazılmaz. */
export function HintBox({ lid, q, locked, onUse }: { lid: string; q: Question; locked: boolean; onUse: (n: number) => void }) {
  const [hints, setHints] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { setHints([]); setErr(null); }, [q.item_id]);
  const total = q.ipucu_sayisi ?? 0;
  if (total === 0) return null;
  const next = () => {
    if (busy || hints.length >= total) return;
    setBusy(true);
    api.hint(lid, q.item_id, hints.length + 1).then(
      (h) => { const all = [...hints, h.metin]; setHints(all); onUse(all.length); },
      () => setErr("İpucu şu an alınamadı."),
    ).finally(() => setBusy(false));
  };
  return (
    <section className="card hints" aria-label="İpuçları">
      {hints.length > 0 && (
        <ol className="hint-list" aria-live="polite">
          {hints.map((h, i) => <li key={i}>{h}</li>)}
        </ol>
      )}
      {err && <p className="muted" role="alert">{err}</p>}
      {!locked && hints.length < total && (
        <button type="button" onClick={next} disabled={busy}>
          💡 {hints.length === 0 ? "İpucu al" : "Bir ipucu daha"} ({hints.length}/{total})
        </button>
      )}
      {hints.length > 0 && !locked && <p className="fine">İpucuyla doğru cevap ustalık puanını artırmaz, ama öğrenmeni hızlandırır.</p>}
    </section>
  );
}

/** Cevaptan sonra: doğru cevap, seçilen şıkkın nedeni, çoklu çözüm yolu, diğer şıkların neden yanlış olduğu, video çözüm. */
export function SolutionPanel({ cozum, chosen }: { cozum: Explanation; chosen: number }) {
  const [tab, setTab] = useState(0);
  const [video, setVideo] = useState(false);
  const picked = cozum.siklar[chosen];
  const sol = cozum.cozumler[tab] ?? cozum.cozumler[0];
  return (
    <section className="card solution" aria-label="Çözüm">
      <p><strong>Doğru cevap: {cozum.dogru_metin}</strong></p>
      {picked && !picked.dogru && <p className="why-picked">Senin seçimin ({picked.metin}): {picked.neden}</p>}
      <div role="tablist" aria-label="Çözüm yolları" className="sol-tabs">
        {cozum.cozumler.map((s, i) => (
          <button key={s.strateji} role="tab" type="button" aria-selected={i === tab} className={i === tab ? "primary" : ""}
            onClick={() => setTab(i)}>{i + 1}. yol: {s.ad}</button>
        ))}
      </div>
      {sol && (
        <ol className="steps" role="tabpanel" aria-label={sol.ad}>
          {sol.adimlar.map((st, i) => (
            <li key={i} className={st.baglam ? "context" : ""}>
              <span>{st.metin}</span>
              {!st.baglam && <code>{pretty(st.once)} = {pretty(st.sonra)}</code>}
            </li>
          ))}
        </ol>
      )}
      <details>
        <summary>Neden diğer şıklar yanlış?</summary>
        <ul className="plain why">
          {cozum.siklar.map((o, i) => (
            <li key={i} className={o.dogru ? "ok" : ""}><strong>{o.metin}</strong>: {o.neden}</li>
          ))}
        </ul>
      </details>
      {video ? <Player lesson={cozum.video} cta={false} />
        : <button type="button" onClick={() => setVideo(true)}>🎬 Video çözümü izle</button>}
    </section>
  );
}
