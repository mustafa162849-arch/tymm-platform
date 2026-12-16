import { useEffect, useMemo, useRef, useState } from "react";
import { api, type Beat, type VideoLesson } from "../api";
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

export function Player({ lesson }: { lesson: VideoLesson }) {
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
      {last && <a className="primary button" href={href({ name: "soru" })}>Şimdi soru çöz</a>}
    </section>
  );
}

export function Lesson({ node, grade }: { node: string | null; grade: number | null }) {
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
