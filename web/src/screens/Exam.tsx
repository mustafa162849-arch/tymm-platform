import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ApiError, api, type Exam as ExamT, type ExamHome, type ExamQuestion, type ExamReport, type ExamStart, type NodeInfo,
} from "../api";
import { href } from "../router";
import { LEVEL_TR, SolutionPanel } from "../Solution";
import { ErrorBox, Loading, percent } from "../ui";

const LETTERS = ["A", "B", "C", "D", "E", "F"];
const LEVEL_NAME: Record<string, string> = { temel: "Temel", orta: "Orta", ileri: "İleri", yeni_nesil: "Yeni nesil" };

export function clock(ms: number): string {
  const s = Math.max(0, Math.ceil(ms / 1000));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
  const mm = String(m).padStart(2, "0"), ss = String(r).padStart(2, "0");
  return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

const go = (id: string | null) => { window.location.hash = href({ name: "deneme", id }); };

/** Deneme ve konu testi: başlangıç, kitapçık ekranı, karne. URL'deki id kaldığı yerden sürdürmeyi sağlar. */
export function Exam({ lid, id, nodes, grade }: { lid: string; id: string | null; nodes: NodeInfo[]; grade: number | null }) {
  const [exam, setExam] = useState<ExamT | null>(null);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    setExam(null);
    setError(null);
    if (!id) return;
    api.exam(lid, id).then(setExam, setError);
  }, [lid, id]);
  if (!id) return <ExamHomeScreen lid={lid} nodes={nodes} grade={grade} />;
  if (error) return <main><ErrorBox error={error} /><a className="button" href={href({ name: "deneme", id: null })}>Denemelerime dön</a></main>;
  if (!exam) return <main><Loading label="Sınav açılıyor…" /></main>;
  if (exam.durum === "tamamlandi") return <ExamResult lid={lid} exam={exam} />;
  return <ExamRun key={exam.id} lid={lid} initial={exam} onDone={setExam} />;
}

// ---------------- başlangıç ----------------
function ExamHomeScreen({ lid, nodes, grade }: { lid: string; nodes: NodeInfo[]; grade: number | null }) {
  const [home, setHome] = useState<ExamHome | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  const [count, setCount] = useState(10);
  const [timed, setTimed] = useState(true);
  const [g, setG] = useState<number>(grade ?? 8);
  const load = useCallback(() => { setError(null); api.exams(lid).then(setHome, setError); }, [lid]);
  useEffect(load, [load]);

  const start = async (b: ExamStart) => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const e = await api.examStart(lid, b);
      go(e.id);
    } catch (e) {
      setError(e);
      if (e instanceof ApiError && e.status === 409) load();
    } finally {
      setBusy(false);
    }
  };
  const grades = useMemo(() => [...new Set(nodes.map((n) => n.sinif).filter((x): x is number => x != null))].sort(), [nodes]);
  const inGrade = nodes.filter((n) => n.sinif === g);
  const toggle = (nid: string) =>
    setPicked((p) => (p.includes(nid) ? p.filter((x) => x !== nid) : p.length >= (home?.bicimler.konu.konu_en_cok ?? 5) ? p : [...p, nid]));

  if (!home) return <main>{error ? <ErrorBox error={error} onRetry={load} /> : <Loading />}</main>;
  const f = home.bicimler;
  const past = home.gecmis;
  const lgsPast = past.filter((x) => x.tur === "lgs");
  const best = lgsPast.reduce((m, x) => Math.max(m, x.net ?? 0), 0);
  return (
    <main>
      <h1>Deneme ve test</h1>
      <ErrorBox error={error} />
      {home.acik && (
        <section className="card accent" aria-label="Açık sınav">
          <h2>Yarım kalan: {home.acik.baslik}</h2>
          <p className="muted">Cevapların kayıtlı. Süreli sınavlarda süre sen yokken de işler.</p>
          <a className="primary button" href={href({ name: "deneme", id: home.acik.id })}>Kaldığın yerden devam et</a>
        </section>
      )}
      {home.ucretsiz_kalan != null && (
        <p className="card soft" role="note">Ücretsiz planda haftada 1 deneme veya test çözebilirsin. Bu hafta kalan: {home.ucretsiz_kalan}.</p>
      )}
      <section className="card exam-format" aria-labelledby="lgs-h">
        <h2 id="lgs-h">📝 LGS Matematik Denemesi</h2>
        <p>{f.lgs.soru} soru · {f.lgs.dakika} dakika · {f.lgs.sinif}. sınıf kapsamı · temel, orta ve yeni nesil sorular.
          Net hesabı: {f.net_kurali}.</p>
        {lgsPast.length > 0 && <p className="muted">Şimdiye kadar {lgsPast.length} deneme · en iyi net {best.toFixed(2)}</p>}
        <button className="primary" type="button" disabled={busy || !!home.acik} onClick={() => start({ tur: "lgs" })}>Denemeyi başlat</button>
      </section>

      <section className="card" aria-labelledby="konu-h">
        <h2 id="konu-h">🎯 Konu testi</h2>
        <p className="muted">En çok {f.konu.konu_en_cok} konu seç. Süreli testte soru başına {f.konu.soru_basi_sn} saniye.</p>
        <div className="row exam-form">
          <label>Sınıf{" "}
            <select value={g} onChange={(e) => setG(Number(e.target.value))}>
              {grades.map((x) => <option key={x} value={x}>{x}. sınıf</option>)}
            </select>
          </label>
          <label>Soru sayısı{" "}
            <select value={count} onChange={(e) => setCount(Number(e.target.value))}>
              {[5, 10, 15, 20].filter((n) => n >= f.konu.en_az && n <= f.konu.en_cok).map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </label>
          <label className="check inline-check"><input type="checkbox" checked={timed} onChange={(e) => setTimed(e.target.checked)} /> Süreli</label>
        </div>
        <fieldset className="topics">
          <legend className="sr-only">Konular</legend>
          {inGrade.map((n) => (
            <label key={n.id} className={`chip ${picked.includes(n.id) ? "on" : ""}`}>
              <input type="checkbox" checked={picked.includes(n.id)} onChange={() => toggle(n.id)} /> {n.ad}
            </label>
          ))}
        </fieldset>
        <button className="primary" type="button" disabled={busy || picked.length === 0 || !!home.acik}
          onClick={() => start({ tur: "konu", dugumler: picked, soru_sayisi: count, sureli: timed })}>
          Testi başlat{picked.length ? ` (${picked.length} konu)` : ""}
        </button>
      </section>

      {past.length > 0 && (
        <section className="card" aria-labelledby="gecmis-h">
          <h2 id="gecmis-h">Geçmiş sınavlarım</h2>
          <ul className="plain history">
            {past.map((x) => (
              <li key={x.id}>
                <a href={href({ name: "deneme", id: x.id })}>
                  <strong>{x.baslik}</strong>
                  <span className="muted">{new Date(x.baslangic).toLocaleDateString("tr-TR")} · {x.dogru}D {x.yanlis}Y {x.bos}B</span>
                  <span className="net">{(x.net ?? 0).toFixed(2)} net</span>
                </a>
              </li>
            ))}
          </ul>
        </section>
      )}
    </main>
  );
}

// ---------------- kitapçık ----------------
function ExamRun({ lid, initial, onDone }: { lid: string; initial: ExamT; onDone: (e: ExamT) => void }) {
  const [qs, setQs] = useState<ExamQuestion[]>(initial.sorular);
  const [cur, setCur] = useState(() => Math.max(0, initial.sorular.findIndex((q) => q.secilen === null)));
  const [error, setError] = useState<unknown>(null);
  const [confirm, setConfirm] = useState(false);
  const [finishing, setFinishing] = useState(false);
  const deadline = useRef(initial.kalan_ms == null ? null : performance.now() + initial.kalan_ms);
  const [left, setLeft] = useState(initial.kalan_ms);
  const shownAt = useRef(performance.now());
  const pending = useRef(0);
  useEffect(() => { shownAt.current = performance.now(); }, [cur]);

  const finish = useCallback(async () => {
    if (finishing) return;
    setFinishing(true);
    setError(null);
    try {
      onDone(await api.examSubmit(lid, initial.id));
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) onDone(await api.exam(lid, initial.id));  // süre dolmuş: sunucu teslim etti
      else { setError(e); setFinishing(false); }
    }
  }, [finishing, lid, initial.id, onDone]);

  useEffect(() => {
    if (deadline.current == null) return;
    const t = window.setInterval(() => {
      const ms = Math.max(0, (deadline.current ?? 0) - performance.now());
      setLeft(ms);
      if (ms <= 0) { window.clearInterval(t); void finish(); }
    }, 500);
    return () => window.clearInterval(t);
  }, [finish]);

  const save = useCallback((k: number, chosen: number | null, flagged?: boolean) => {
    const spent = Math.round(performance.now() - shownAt.current);
    shownAt.current = performance.now();
    const prev = qs[k];
    if (!prev) return;
    setQs((all) => all.map((q) => (q.sira === k ? { ...q, secilen: chosen, isaretli: flagged ?? q.isaretli } : q)));   // anında göster
    pending.current += 1;
    api.examAnswer(lid, initial.id, { sira: k, chosen_index: chosen, sure_ms: Math.min(spent, 3_600_000), ...(flagged === undefined ? {} : { isaretli: flagged }) })
      .then((r) => {
        setError(null);
        if (r.kalan_ms != null) deadline.current = performance.now() + r.kalan_ms;      // sunucu saatine eşitle
      }, async (e: unknown) => {
        if (e instanceof ApiError && e.status === 409) { onDone(await api.exam(lid, initial.id)); return; }
        setQs((all) => all.map((q) => (q.sira === k ? prev : q)));                   // kaydedilemedi: geri al
        setError(e);
      }).finally(() => { pending.current -= 1; });
  }, [lid, initial.id, qs, onDone]);

  const q = qs[cur];
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (!q || (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT"))) return;
      const key = e.key.toUpperCase();
      const i = /^[1-6]$/.test(key) ? Number(key) - 1 : LETTERS.indexOf(key);
      if (i >= 0 && i < q.options.length) { e.preventDefault(); save(q.sira, q.secilen === i ? null : i); }
      else if (e.key === "ArrowRight") setCur((c) => Math.min(qs.length - 1, c + 1));
      else if (e.key === "ArrowLeft") setCur((c) => Math.max(0, c - 1));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [q, qs.length, save]);

  if (!q) return <main><ErrorBox error={new Error("Sınavda soru yok.")} /></main>;
  const answered = qs.filter((x) => x.secilen !== null).length;
  const flagged = qs.filter((x) => x.isaretli).length;
  const low = left != null && left < 5 * 60_000;
  return (
    <main className="exam">
      <div className="exam-bar card" role="region" aria-label="Sınav durumu">
        <strong className="exam-title">{initial.baslik}</strong>
        {left != null ? (
          <span className={`timer ${low ? "low" : ""}`} role="timer" aria-label="Kalan süre">⏱ {clock(left)}</span>
        ) : <span className="muted">Süresiz</span>}
        <span className="muted" aria-live="polite">{answered}/{qs.length} cevaplandı{flagged ? ` · ${flagged} işaretli` : ""}</span>
      </div>
      <ErrorBox error={error} />

      <nav className="optik" aria-label="Soru listesi">
        {qs.map((x, i) => (
          <button key={x.sira} type="button" onClick={() => setCur(i)} aria-current={i === cur ? "step" : undefined}
            className={`cell ${x.secilen !== null ? "done" : ""} ${x.isaretli ? "flag" : ""}`}
            aria-label={`Soru ${i + 1}${x.secilen !== null ? `, cevap ${LETTERS[x.secilen]}` : ", boş"}${x.isaretli ? ", işaretli" : ""}`}>
            {i + 1}{x.secilen !== null && <small>{LETTERS[x.secilen]}</small>}
          </button>
        ))}
      </nav>

      <section className="card question" aria-labelledby={`eq-${q.sira}`}>
        <p className="meta">
          <span className="badge">Soru {cur + 1}/{qs.length}</span>
          <span className={`badge level-${q.zorluk}`}>{LEVEL_TR[q.zorluk]}</span>
          {q.yeni_nesil && <span className="badge soft">Yeni nesil</span>}
        </p>
        <h2 id={`eq-${q.sira}`} className="stem">{q.stem}</h2>
        <div role="group" aria-label="Şıklar" className="options">
          {q.options.map((o, i) => (
            <button key={i} type="button" className={`option ${q.secilen === i ? "chosen" : ""}`} aria-pressed={q.secilen === i}
              onClick={() => save(q.sira, q.secilen === i ? null : i)}>
              <span className="letter" aria-hidden="true">{LETTERS[i]}</span><span>{o}</span>
            </button>
          ))}
        </div>
        <div className="row between exam-tools">
          <button type="button" className={q.isaretli ? "primary" : ""} aria-pressed={q.isaretli}
            onClick={() => save(q.sira, q.secilen, !q.isaretli)}>🚩 {q.isaretli ? "İşareti kaldır" : "Sonra bakacağım"}</button>
          {q.secilen !== null && <button type="button" className="link" onClick={() => save(q.sira, null)}>Cevabı sil (boş bırak)</button>}
        </div>
      </section>

      <div className="row between">
        <button type="button" disabled={cur === 0} onClick={() => setCur(cur - 1)}>← Önceki</button>
        {cur < qs.length - 1
          ? <button type="button" className="primary" onClick={() => setCur(cur + 1)}>Sonraki →</button>
          : <button type="button" className="primary" onClick={() => setConfirm(true)}>Sınavı bitir</button>}
      </div>

      {!confirm ? (
        <p className="center"><button type="button" className="link" onClick={() => setConfirm(true)}>Sınavı bitir</button></p>
      ) : (
        <section className="card accent" aria-labelledby="teslim-h">
          <h2 id="teslim-h">Sınavı bitirmek istiyor musun?</h2>
          <p>{qs.length - answered} boş{flagged ? `, ${flagged} işaretli` : ""} soru var. Teslimden sonra cevaplar değişmez.</p>
          <div className="row">
            <button type="button" className="primary" disabled={finishing} onClick={() => void finish()}>
              {finishing ? "Değerlendiriliyor…" : "Evet, bitir"}</button>
            <button type="button" onClick={() => setConfirm(false)}>Devam et</button>
            {initial.tur !== "lgs" && initial.sure_ms == null && (
              <button type="button" className="link" onClick={() => { void api.examCancel(lid, initial.id).then(() => go(null), setError); }}>
                Vazgeç (sonuç kaydedilmez)</button>
            )}
          </div>
        </section>
      )}
    </main>
  );
}

// ---------------- karne ----------------
type Filter = "hepsi" | "yanlis" | "bos" | "dogru";

function ExamResult({ lid, exam }: { lid: string; exam: ExamT }) {
  const r = exam.sonuc as ExamReport;
  const [filter, setFilter] = useState<Filter>(r.yanlis + r.bos > 0 ? "yanlis" : "hepsi");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const start = async (b: ExamStart) => {
    if (busy) return;
    setBusy(true);
    try { go((await api.examStart(lid, b)).id); } catch (e) { setError(e); } finally { setBusy(false); }
  };
  const shown = exam.sorular.filter((q) => filter === "hepsi" || q.durum === filter);
  return (
    <main>
      <h1>{exam.baslik}: sonuç</h1>
      {exam.bitis_nedeni === "sure" && <p className="card soft" role="note">⏱ Süre doldu; sınavın otomatik teslim edildi.</p>}
      <div className="stats four" aria-label="Özet">
        <div className="card ok"><strong>{r.dogru}</strong><span>Doğru</span></div>
        <div className="card no"><strong>{r.yanlis}</strong><span>Yanlış</span></div>
        <div className="card"><strong>{r.bos}</strong><span>Boş</span></div>
        <div className="card accent"><strong>{r.net.toFixed(2)}</strong><span>Net</span></div>
      </div>
      <p className="muted">Başarı {percent(r.basari)} · süre {clock(r.sure_ms)} · soru başına ortalama {Math.round(r.ort_sure_ms / 1000)} sn
        · 3 yanlış 1 doğruyu götürür.</p>
      <ErrorBox error={error} />

      {r.calisma_plani.length > 0 && (
        <section className="card accent" aria-labelledby="zayif-h">
          <h2 id="zayif-h">Zayıf noktaların ve çalışma planın</h2>
          <p className="muted">Yanlışların hata defterine eklendi; bu konular tekrar takvimine ve Bugün planına girdi.</p>
          <ol className="plan">
            {r.calisma_plani.map((p) => (
              <li key={p.dugum}>
                <strong>{p.ad}</strong>{p.ustalik != null && <span className="muted"> · ustalık {percent(p.ustalik)}</span>}
                {p.once.length > 0 && <p className="fine">Önce pekiştir: {p.once.map((x) => x.ad).join(", ")}</p>}
                <span className="actions">
                  {p.ders && <a className="button" href={href({ name: "ders", node: p.dugum })}>Dersi izle</a>}
                  <button type="button" disabled={busy} onClick={() => void start({ tur: "konu", dugumler: [p.dugum], soru_sayisi: 10 })}>
                    Bu konudan 10 soru</button>
                </span>
              </li>
            ))}
          </ol>
        </section>
      )}

      <section className="card" aria-labelledby="konu-sonuc-h">
        <h2 id="konu-sonuc-h">Konu bazında</h2>
        <ul className="plain bars">
          {r.konular.map((k) => (
            <li key={k.dugum} className={r.zayif.includes(k.dugum) ? "weak" : ""}>
              <span>{k.ad}</span>
              <span className="bar" aria-hidden="true"><span style={{ width: `${Math.round(k.basari * 100)}%` }} /></span>
              <span className="muted">{k.dogru}D {k.yanlis}Y {k.bos}B · {k.net.toFixed(2)} net</span>
            </li>
          ))}
        </ul>
        <p className="fine">Zorluğa göre: {Object.entries(r.zorluk).map(([k, v]) => `${LEVEL_NAME[k] ?? k} ${v.dogru}/${v.soru}`).join(" · ")}</p>
      </section>

      {r.yanilgilar.length > 0 && (
        <section className="card" aria-labelledby="yanilgi-h">
          <h2 id="yanilgi-h">Tekrarlayan hata türlerin</h2>
          <ul>{r.yanilgilar.map((m) => <li key={m.kod}>{m.metin ?? m.kod} <span className="muted">({m.sayi} kez)</span></li>)}</ul>
        </section>
      )}

      <div className="row">
        {r.yanlis + r.bos > 0 && (
          <button type="button" className="primary" disabled={busy} onClick={() => void start({ tur: "yanlis", kaynak_sinav: exam.id })}>
            Yanlış ve boşlarımı tekrar çöz ({r.yanlis + r.bos})</button>
        )}
        <a className="button" href={href({ name: "deneme", id: null })}>Denemelerim</a>
        <a className="button" href={href({ name: "bugun" })}>Planıma git</a>
      </div>

      <section aria-labelledby="inceleme-h">
        <h2 id="inceleme-h">Soru soru çözümler</h2>
        <div role="tablist" aria-label="Süz" className="row">
          {(["yanlis", "bos", "dogru", "hepsi"] as Filter[]).map((f) => (
            <button key={f} role="tab" type="button" aria-selected={filter === f} className={filter === f ? "primary" : ""}
              onClick={() => setFilter(f)}>
              {{ yanlis: "Yanlışlar", bos: "Boşlar", dogru: "Doğrular", hepsi: "Tümü" }[f]} ({f === "hepsi" ? exam.sorular.length : exam.sorular.filter((q) => q.durum === f).length})
            </button>
          ))}
        </div>
        {shown.map((q) => (
          <article key={q.sira} className={`card review ${q.durum ?? ""}`} aria-label={`Soru ${q.sira + 1}`}>
            <p className="meta">
              <span className="badge">Soru {q.sira + 1}</span>
              <span className={`badge ${q.durum === "dogru" ? "ok" : q.durum === "yanlis" ? "warn" : ""}`}>
                {q.durum === "dogru" ? "Doğru" : q.durum === "yanlis" ? "Yanlış" : "Boş"}</span>
              <span className={`badge level-${q.zorluk}`}>{LEVEL_TR[q.zorluk]}</span>
            </p>
            <h3 className="stem">{q.stem}</h3>
            <ul className="plain opts">
              {q.options.map((o, i) => (
                <li key={i} className={i === q.dogru_index ? "right" : i === q.secilen ? "wrong" : ""}>
                  <b>{LETTERS[i]})</b> {o}{i === q.secilen ? " ← senin cevabın" : ""}
                </li>
              ))}
            </ul>
            {q.cozum && <SolutionPanel cozum={q.cozum} chosen={q.secilen ?? -1} />}
          </article>
        ))}
      </section>
    </main>
  );
}
