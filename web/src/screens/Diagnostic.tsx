import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api, type Diagnostic as Diag } from "../api";
import { href } from "../router";
import { QuestionCard } from "../QuestionCard";
import { ErrorBox, Loading, percent } from "../ui";

const STATUS_CLASS: Record<string, string> = { biliyor: "ok", bilmiyor: "todo", kararli_degil: "mid", olculemedi: "muted" };

export function Diagnostic({ lid }: { lid: string }) {
  const [d, setD] = useState<Diag | null>(null);
  const [phase, setPhase] = useState<"loading" | "intro" | "run" | "paused">("loading");
  const [error, setError] = useState<unknown>(null);
  const [chosen, setChosen] = useState<number | null>(null);
  const busy = useRef(false);

  useEffect(() => {
    api.diagCurrent(lid).then(
      (cur) => {
        setD(cur);
        setPhase(cur === null ? "intro" : cur.durum === "duraklatildi" ? "paused" : "run");
      },
      (e: unknown) => { setError(e); setPhase("intro"); },
    );
  }, [lid]);

  const start = useCallback(async () => {
    setError(null);
    try {
      setD(await api.diagStart(lid));
      setPhase("run");
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {      // başka sekmede açılmış: onu sürdür
        const cur = await api.diagCurrent(lid);
        setD(cur);
        setPhase(cur === null ? "intro" : "run");
      } else setError(e);
    }
  }, [lid]);

  const answer = useCallback((i: number, ms: number) => {
    if (!d?.soru || busy.current) return;
    busy.current = true;
    setChosen(i);
    api.diagAnswer(lid, d.id, d.soru.item_id, i, Math.min(ms, 3_600_000)).then(
      (nd) => { setD(nd); setChosen(null); },
      (e: unknown) => { setError(e); setChosen(null); },
    ).finally(() => { busy.current = false; });
  }, [lid, d]);

  const pause = useCallback(async () => {
    if (!d) return;
    try {
      await api.diagPause(lid, d.id);
      setPhase("paused");
    } catch (e) {
      setError(e);
    }
  }, [lid, d]);

  if (phase === "loading") return <main><Loading /></main>;
  if (phase === "intro") {
    return (
      <main className="narrow">
        <h1>Seviye tanılama</h1>
        <div className="card">
          <p>Yaklaşık 15-25 soru. Not verilmez; amaç nereden başlayacağını bulmak. Bilmediğin soruda tahmin
            yerine en mantıklı gelen şıkkı seç. İstediğin an ara verebilirsin.</p>
          <ErrorBox error={error} />
          <button className="primary" type="button" onClick={start}>Başlat</button>
        </div>
      </main>
    );
  }
  if (phase === "paused" && d) {
    return (
      <main className="narrow">
        <div className="card">
          <h2>Ara verdin ☕</h2>
          <p>{d.madde_sayisi} soru cevapladın. Kaldığın yerden devam edebilirsin.</p>
          <button className="primary" type="button" onClick={() => setPhase("run")}>Devam et</button>
        </div>
      </main>
    );
  }
  if (!d) return <main><ErrorBox error={error} /></main>;

  if (d.durum === "tamamlandi") {
    return (
      <main>
        <h1>Tanılama sonucu</h1>
        <ul className="results">
          {(d.sonuc ?? []).map((r) => (
            <li key={r.dugum} className={`card result ${STATUS_CLASS[r.durum] ?? ""}`}>
              <strong>{r.ad}</strong>
              <span>{r.etiket} · {percent(r.p)}</span>
              <span className="muted">{r.neden}</span>
            </li>
          ))}
        </ul>
        {Object.entries(d.ogrenme_yolu ?? {}).map(([target, steps]) => (
          <section key={target} className="card">
            <h2>Öğrenme yolun</h2>
            <ol>
              {steps.map((st) => <li key={st.node_id}><strong>{st.name}</strong> — {st.message}</li>)}
            </ol>
          </section>
        ))}
        <a className="primary button" href={href({ name: "bugun" })}>Planıma git</a>
      </main>
    );
  }
  return (
    <main>
      <div className="row between">
        <span className="muted" aria-live="polite">Soru {d.madde_sayisi + 1}</span>
        <button className="link" type="button" onClick={pause}>Ara ver</button>
      </div>
      <ErrorBox error={error} />
      {d.soru ? (
        <QuestionCard key={d.soru.item_id} q={d.soru} onAnswer={answer} locked={chosen !== null} chosen={chosen} />
      ) : (
        <div className="card"><p>Şu an sorulacak uygun soru bulunamadı.</p>
          <a className="button" href={href({ name: "bugun" })}>Planıma dön</a></div>
      )}
    </main>
  );
}
