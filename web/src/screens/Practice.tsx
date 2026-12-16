import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api, type AttemptResult, type Question } from "../api";
import { href } from "../router";
import { QuestionCard } from "../QuestionCard";
import { HintBox, QuestionMeta, SolutionPanel } from "../Solution";
import { ErrorBox, Loading, percent } from "../ui";

type State =
  | { k: "loading" }
  | { k: "empty" }
  | { k: "error"; error: unknown }
  | { k: "asking"; q: Question; sending: number | null }
  | { k: "result"; q: Question; chosen: number; r: AttemptResult };

export function Practice({ lid, names }: { lid: string; names: Record<string, string> }) {
  const [s, setS] = useState<State>({ k: "loading" });
  const [streak, setStreak] = useState(0);
  const hintsUsed = useRef(0);

  const load = useCallback(() => {
    setS({ k: "loading" });
    api.nextItem(lid).then(
      (q) => { hintsUsed.current = 0; setS({ k: "asking", q, sending: null }); },
      (error: unknown) => setS(error instanceof ApiError && error.status === 404 ? { k: "empty" } : { k: "error", error }),
    );
  }, [lid]);
  useEffect(load, [load]);

  const busy = useRef(false);
  const answer = useCallback((i: number, ms: number) => {
    if (s.k !== "asking" || busy.current) return;      // çift tıklama tek cevap
    busy.current = true;
    const q = s.q;
    setS({ k: "asking", q, sending: i });
    api.attempt(lid, q.item_id, i, Math.min(ms, 3_600_000), hintsUsed.current).then(
      (r) => {
        setStreak((n) => (r.correct ? n + 1 : 0));
        setS({ k: "result", q, chosen: i, r });
      },
      (error: unknown) => setS({ k: "error", error }),
    ).finally(() => { busy.current = false; });
  }, [lid, s]);

  if (s.k === "loading") return <main><Loading label="Sıradaki soru hazırlanıyor…" /></main>;
  if (s.k === "error") return <main><ErrorBox error={s.error} onRetry={load} /></main>;
  if (s.k === "empty") {
    return (
      <main>
        <div className="card">
          <h2>Şimdilik soru kalmadı 🎉</h2>
          <p>Bu konulardaki tüm yayındaki soruları tamamladın ya da ustalaştın. İlerlemene göz at ya da bildiğin
            bir konuyu “Bana öğret” ile anlat.</p>
          <a className="button" href={href({ name: "ilerleme" })}>İlerlemem</a>
        </div>
      </main>
    );
  }
  const chosen = s.k === "result" ? s.chosen : s.sending;
  return (
    <main>
      {streak >= 3 && <p className="streak" aria-live="polite">🔥 {streak} doğru üst üste</p>}
      <QuestionMeta q={s.q} />
      <QuestionCard q={s.q} onAnswer={answer} locked={s.k === "result" || s.sending !== null} chosen={chosen}
        verdict={s.k === "result" ? s.r.correct : null} />
      <HintBox lid={lid} q={s.q} locked={s.k === "result"} onUse={(n) => { hintsUsed.current = n; }} />
      {s.k === "result" && (
        <section className={`card feedback ${s.r.correct ? "ok" : "no"}`} aria-live="assertive">
          {s.r.correct ? (
            <p><strong>Doğru!</strong> Bu konudaki ustalığın {percent(s.r.p_known)}.</p>
          ) : (
            <>
              <p><strong>Bu sefer olmadı.</strong> {s.r.cozum ? "Aşağıda hatanın nedeni ve adım adım çözüm var."
                : s.r.misconception_text
                  ? <>Sık yapılan bir karışıklık olabilir: <em>{s.r.misconception_text}</em>.</>
                  : "Adımları yavaşça tekrar dene."}</p>
              {s.r.remediation && s.r.remediation.length > 1 && (
                <p className="muted">Önce şunları pekiştirmek işini kolaylaştırır: {s.r.remediation.slice(0, -1)
                  .map((n) => names[n] ?? n).join(", ")}.</p>
              )}
              <p className="muted">Bu soru hata defterine eklendi; birkaç gün içinde benzerini tekrar göreceksin.</p>
            </>
          )}
          <button className="primary" type="button" onClick={load} autoFocus>Sonraki soru</button>
        </section>
      )}
      {s.k === "result" && s.r.cozum && <SolutionPanel cozum={s.r.cozum} chosen={s.chosen} />}
    </main>
  );
}
