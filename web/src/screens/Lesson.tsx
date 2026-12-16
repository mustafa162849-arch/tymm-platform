import { useEffect, useMemo, useRef, useState } from "react";
import { api, type AttemptResult, type Beat, type LessonSummary, type Question, type VideoLesson } from "../api";
import { QuestionCard } from "../QuestionCard";
import { QuestionMeta, SolutionPanel } from "../Solution";
import { href } from "../router";
import { ErrorBox, Loading, useAsync } from "../ui";

/** Denklem metnini okunur biçime çevirir: 2*x → 2·x, ^ → üs. */
export function pretty(eq: string): string {
  return eq.replace(/\*/g, "·").replace(/\^\(1\/2\)/g, "^½").replace(/\^(\d+)/g, (_, d: string) =>
    d.split("").map((c) => "⁰¹²³⁴⁵⁶⁷⁸⁹"[Number(c)] ?? c).join("")).replace(/\s*=\s*/g, " = ");
}

/** Sahnenin ekranda kalma süresi (ms): okunabilirlik için metin uzunluğuyla orantılı. */
export function beatDuration(b: Beat): number {
  return Math.min(14000, 2500 + b.narration.length * 60);
}

function speak(text: string): void {
  if (!("speechSynthesis" in window)) return;
  window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.lang = "tr-TR";
  window.speechSynthesis.speak(u);
}

export function Player({ lesson, cta = true }: { lesson: Pick<VideoLesson, "node_id" | "title" | "beats">; cta?: boolean }) {
  const [i, setI] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [voice, setVoice] = useState(false);
  const total = lesson.beats.length;
  const beat = lesson.beats[i] as Beat;
  const canVoice = typeof window !== "undefined" && "speechSynthesis" in window;
  const last = i === total - 1;

  useEffect(() => { setI(0); setPlaying(false); }, [lesson.node_id]);
  useEffect(() => {
    if (voice) speak(beat.narration);
    return () => { if (canVoice) window.speechSynthesis.cancel(); };
  }, [i, voice, beat.narration, canVoice]);
  useEffect(() => {
    if (!playing) return;
    if (last) { setPlaying(false); return; }
    const t = setTimeout(() => setI((n) => Math.min(total - 1, n + 1)), beatDuration(beat));
    return () => clearTimeout(t);
  }, [playing, i, last, total, beat]);

  // En son gösterilen denklem ekranda kalır (anlatım sahneleri arasında kaybolmaz)
  const shown = useMemo(() => {
    for (let k = i; k >= 0; k--) { const e = lesson.beats[k]?.equation; if (e) return e; }
    return null;
  }, [i, lesson.beats]);

  return (
    <section className="card player" aria-label={lesson.title}>
      <div className="stage" aria-live="polite">
        {shown && <p className="equation" data-testid="denklem">{pretty(shown)}</p>}
        <p className="narration" data-testid="anlatim">{beat.narration}</p>
      </div>
      <div className="progress" role="progressbar" aria-valuemin={1} aria-valuemax={total} aria-valuenow={i + 1}
        aria-label="Ders ilerlemesi"><span style={{ width: `${((i + 1) / total) * 100}%` }} /></div>
      <p className="muted">Sahne {i + 1} / {total}</p>
      <div className="row">
        <button type="button" onClick={() => { setPlaying(false); setI((n) => Math.max(0, n - 1)); }} disabled={i === 0}>Geri</button>
        <button type="button" className="primary" onClick={() => { if (last) setI(0); setPlaying((p) => !p); }}>
          {playing ? "Duraklat" : last ? "Baştan oynat" : "Oynat"}</button>
        <button type="button" onClick={() => { setPlaying(false); setI((n) => Math.min(total - 1, n + 1)); }} disabled={last}>İleri</button>
      </div>
      {canVoice && (
        <label className="inline"><input type="checkbox" checked={voice} onChange={(e) => setVoice(e.target.checked)} /> Sesli anlat</label>
      )}
      {last && cta && <a className="primary button" href={href({ name: "soru" })}>Şimdi soru çöz</a>}
    </section>
  );
}

/** Konu özeti kartı (kural, örnek adımlar, sık hatalar, ipucu, çözüm yolları). */
export function SummaryCard({ ozet }: { ozet: LessonSummary }) {
  return (
    <section className="card summary" aria-label="Konu özeti">
      <h3>Konu özeti</h3>
      <p><strong>Kural:</strong> {ozet.kural}</p>
      <p><strong>Örnek:</strong> {ozet.ornek}</p>
      <ol>{ozet.adimlar.map((a, i) => <li key={i}>{a}</li>)}</ol>
      <p className="muted">Cevap: {ozet.cevap}</p>
      {ozet.sik_hatalar.length > 0 && (
        <><p><strong>Sık yapılan hatalar</strong></p>
          <ul>{ozet.sik_hatalar.map((h, i) => <li key={i}>⚠️ {h}</li>)}</ul></>
      )}
      <p><strong>İpucu:</strong> {ozet.ipucu}</p>
      {ozet.stratejiler.length > 1 && <p className="muted">Çözüm yolları: {ozet.stratejiler.join(" · ")}</p>}
    </section>
  );
}

type CheckState = { q: Question; chosen: number | null; r: AttemptResult | null };

/** Video ardı kontrol: temel, orta ve yeni nesil birer soru; her cevaptan sonra tam çözüm. */
export function LessonCheck({ lid, ids }: { lid: string; ids: string[] }) {
  const [i, setI] = useState(0);
  const [st, setSt] = useState<CheckState | null>(null);
  const [score, setScore] = useState(0);
  const [err, setErr] = useState<unknown>(null);
  const shown = useRef(0);
  useEffect(() => {
    if (i >= ids.length) return;
    setSt(null);
    api.item(lid, ids[i] as string).then((q) => { shown.current = performance.now(); setSt({ q, chosen: null, r: null }); }, setErr);
  }, [lid, ids, i]);
  if (err) return <ErrorBox error={err} onRetry={() => { setErr(null); setI((n) => n); }} />;
  if (i >= ids.length) {
    return <section className="card" aria-live="polite"><h3>Kontrol bitti: {score} / {ids.length} doğru</h3>
      <a className="primary button" href={href({ name: "soru" })}>Uyarlanabilir çalışmaya geç</a></section>;
  }
  if (!st) return <Loading label="Kontrol sorusu hazırlanıyor…" />;
  const answer = (k: number, ms: number) => {
    if (st.chosen !== null) return;
    setSt({ ...st, chosen: k });
    api.attempt(lid, st.q.item_id, k, Math.min(ms, 3_600_000)).then((r) => {
      if (r.correct) setScore((n) => n + 1);
      setSt({ ...st, chosen: k, r });
    }, setErr);
  };
  return (
    <section aria-label="Video ardı kontrol soruları">
      <h3>Anladın mı? Kontrol sorusu {i + 1} / {ids.length}</h3>
      <QuestionMeta q={st.q} />
      <QuestionCard q={st.q} onAnswer={answer} locked={st.chosen !== null} chosen={st.chosen} verdict={st.r ? st.r.correct : null} />
      {st.r?.cozum && st.chosen !== null && <SolutionPanel cozum={st.r.cozum} chosen={st.chosen} />}
      {st.r && <button className="primary" type="button" onClick={() => setI((n) => n + 1)}>
        {i + 1 < ids.length ? "Sonraki kontrol sorusu" : "Sonucu gör"}</button>}
    </section>
  );
}

export function Lesson({ node, grade, lid }: { node: string | null; grade: number | null; lid?: string }) {
  const list = useAsync(() => api.videos(), []);
  const open = useAsync(() => (node ? api.video(node) : Promise.resolve(null)), [node]);
  const ref = useRef<HTMLHeadingElement>(null);
  useEffect(() => { if (open.data) ref.current?.focus(); }, [open.data]);

  const groups = useMemo(() => {
    const m = new Map<number, typeof list.data>();
    for (const l of list.data ?? []) m.set(l.sinif ?? 0, [...(m.get(l.sinif ?? 0) ?? []), l]);
    return [...m.entries()].sort((a, b) => Math.abs(a[0] - (grade ?? 6)) - Math.abs(b[0] - (grade ?? 6)) || a[0] - b[0]);
  }, [list.data, grade]);

  return (
    <main>
      <h1>Ders videoları</h1>
      <p className="muted">Adım adım anlatım: izle, durdur, geri sar. İstersen sesli dinle.</p>
      {(list.loading || open.loading) && <Loading />}
      <ErrorBox error={list.error ?? open.error} onRetry={() => { list.reload(); open.reload(); }} />
      {open.data && (
        <>
          <h2 ref={ref} tabIndex={-1}>{open.data.ad} · {open.data.sinif}. sınıf</h2>
          {open.data.taslak && <p className="card soft" role="note">Taslak içerik: resmî programla henüz uzman doğrulamasından geçmedi.</p>}
          <Player lesson={open.data} />
          {open.data.ozet && <SummaryCard ozet={open.data.ozet} />}
          {lid && open.data.kontrol && open.data.kontrol.length > 0 && <LessonCheck key={open.data.node_id} lid={lid} ids={open.data.kontrol} />}
          <a className="button" href="#/ders">Tüm dersler</a>
        </>
      )}
      {!node && groups.map(([g, ls]) => (
        <section key={g} aria-label={`${g}. sınıf dersleri`}>
          <h2>{g}. sınıf{g === grade ? " (senin sınıfın)" : ""}</h2>
          <ul className="plain lessons">
            {(ls ?? []).map((l) => (
              <li key={l.node_id} className="card task">
                <span className="icon" aria-hidden="true">🎬</span>
                <div><strong>{l.ad}</strong><p className="muted">{l.sahne} sahne</p></div>
                <a className="button" href={href({ name: "ders", node: l.node_id })} aria-label={`${l.ad} dersini izle`}>İzle</a>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </main>
  );
}
