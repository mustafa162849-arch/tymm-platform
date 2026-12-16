import { useState, type FormEvent } from "react";
import { api, type Account, type Classroom, type NodeInfo } from "../api";
import { TeacherLessons } from "./Live";
import { AccountMenu, ErrorBox, Loading, VerifyBanner, percent, useAsync } from "../ui";

const SYMBOL: Record<string, { s: string; label: string }> = {
  ustalik: { s: "✓", label: "Ustalaştı" },
  kuruluyor: { s: "…", label: "Öğreniyor" },
  baslamadi: { s: "·", label: "Başlamadı" },
  unutma_riski: { s: "↻", label: "Tekrar zamanı" },
};
const STATUS_LABEL: Record<string, string> = { baslamadi: "başlamadı", devam: "devam", tamamlandi: "tamamlandı", gecikti: "gecikti" };

function JoinCode({ cid }: { cid: string }) {
  const [code, setCode] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  return (
    <div className="card">
      <h2>Öğrenciler nasıl katılır?</h2>
      <p className="muted">Kodu öğrencilerle paylaşın; öğrenci “İlerleme” ekranından kodu girer.</p>
      {code ? <textarea readOnly className="code" rows={3} value={code} aria-label="Sınıf kodu" onFocus={(e) => e.currentTarget.select()} />
        : <button type="button" onClick={() => api.classJoinCode(cid).then((r) => setCode(r.kod), setError)}>Sınıf kodunu göster</button>}
      <ErrorBox error={error} />
    </div>
  );
}

function Heat({ cid, tick }: { cid: string; tick: number }) {
  const h = useAsync(() => api.heatmap(cid), [cid, tick]);
  const m = useAsync(() => api.classMisconceptions(cid), [cid, tick]);
  if (h.loading) return <Loading />;
  if (h.error || !h.data) return <ErrorBox error={h.error} onRetry={h.reload} />;
  const { sutunlar, satirlar } = h.data;
  if (satirlar.length === 0) return <p className="card">Sınıfta henüz öğrenci yok. Aşağıdaki kodu paylaşın.</p>;
  return (
    <>
      <div className="scroll">
        <table className="heat">
          <caption className="sr-only">Öğrenci ve kazanım ustalık haritası</caption>
          <thead>
            <tr><th scope="col">Öğrenci</th>{sutunlar.map((c) => <th key={c.dugum} scope="col">{c.ad}</th>)}</tr>
          </thead>
          <tbody>
            {satirlar.map((r) => (
              <tr key={r.ogrenci_id}>
                <th scope="row">{r.ad}</th>
                {sutunlar.map((c) => {
                  const cell = r.hucreler[c.dugum];
                  const st = SYMBOL[cell?.durum ?? "baslamadi"] ?? SYMBOL["baslamadi"]!;
                  return (
                    <td key={c.dugum} className={`h-${cell?.durum}`} title={`${st.label} ${percent(cell?.p)}`}>
                      <span aria-hidden="true">{st.s}</span><span className="sr-only">{st.label} {percent(cell?.p)}</span>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="fine">✓ ustalaştı · … öğreniyor · ↻ tekrar zamanı · · başlamadı. Satırlar ada göre sıralıdır.</p>
      <h2>Sınıfta öne çıkan yanılgılar</h2>
      {m.data && m.data.length === 0 && <p className="muted">Açık yanılgı yok.</p>}
      <ul className="plain">
        {(m.data ?? []).map((x) => (
          <li key={x.yanilgi} className="card">
            <strong>{x.aciklama}</strong> <span className="muted">· {x.ogrenci} öğrenci</span>
            <p className="action">👉 {x.oneri}</p>
          </li>
        ))}
      </ul>
    </>
  );
}

function Assignments({ cid, nodes, onChange, tick }: { cid: string; nodes: NodeInfo[]; onChange: () => void; tick: number }) {
  const list = useAsync(() => api.classAssignments(cid), [cid, tick]);
  const [node, setNode] = useState(nodes[0]?.id ?? "");
  const [due, setDue] = useState(() => new Date(Date.now() + 3 * 86400_000).toISOString().slice(0, 10));
  const [n, setN] = useState(5);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [done, setDone] = useState<string | null>(null);

  async function create(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      const r = await api.createAssignment(cid, node, due, n);
      setDone(`${r.ogrenciler.length} öğrenciye gönderildi.`);
      onChange();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <form className="card form" onSubmit={create}>
        <h2>Ödev ver</h2>
        <p className="muted">Seçtiğiniz kazanımda ustalığı %80 altındaki öğrencilere otomatik gider.</p>
        <label>
          Kazanım
          <select value={node} onChange={(e) => setNode(e.target.value)}>
            {nodes.map((x) => <option key={x.id} value={x.id}>{x.ad}</option>)}
          </select>
        </label>
        <label>Son gün<input type="date" value={due} onChange={(e) => setDue(e.target.value)} required /></label>
        <label>
          Soru sayısı
          <input type="number" min={1} max={20} value={n} onChange={(e) => setN(Number(e.target.value))} />
        </label>
        <ErrorBox error={error} />
        {done && <p role="status" className="ok-text">{done}</p>}
        <button className="primary" type="submit" disabled={busy || !node}>Ödevi gönder</button>
      </form>
      <h2>Verilen ödevler</h2>
      {list.data && list.data.length === 0 && <p className="muted">Henüz ödev yok.</p>}
      <ul className="plain">
        {(list.data ?? []).map((a) => (
          <li key={a.id} className="card">
            <strong>{a.ad}</strong> <span className="muted">· son gün {new Date(a.son_gun).toLocaleDateString("tr-TR")}</span>
            <p>{a.tamamlayan}/{a.hedef} öğrenci tamamladı</p>
            <ul className="plain muted">
              {a.ilerleme.map((p) => <li key={p.ogrenci_id}>{p.ad}: {p.cozulen}/{p.toplam} · {STATUS_LABEL[p.durum] ?? p.durum}</li>)}
            </ul>
          </li>
        ))}
      </ul>
    </>
  );
}

export function Teacher({ account, nodes, onLogout }: { account: Account; nodes: NodeInfo[]; onLogout: () => void }) {
  const classes = useAsync(() => api.classes(), []);
  const [pick, setPick] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const [name, setName] = useState("");
  const [grade, setGrade] = useState(6);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const cls: Classroom | undefined = classes.data?.find((c) => c.id === pick) ?? classes.data?.[0];

  async function create(e: FormEvent) {
    e.preventDefault();
    if (busy || !name.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const c = await api.createClass(name.trim(), account.ad, grade);
      setName("");
      setPick(c.id);
      classes.reload();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="shell">
      <header className="top">
        <span className="brand">TYMM Öğretmen</span>
        <AccountMenu name={account.ad} onLogout={onLogout} />
      </header>
      <main className="wide">
        <h1>Sınıflarım</h1>
        <VerifyBanner account={account} />
        {classes.loading && <Loading />}
        <ErrorBox error={classes.error} onRetry={classes.reload} />
        {classes.data && classes.data.length > 0 && (
          <div className="row" role="tablist" aria-label="Sınıflar">
            {classes.data.map((c) => (
              <button key={c.id} type="button" role="tab" aria-selected={c.id === cls?.id}
                className={c.id === cls?.id ? "primary" : ""} onClick={() => setPick(c.id)}>{c.ad} ({c.ogrenciler.length})</button>
            ))}
          </div>
        )}
        <form className="card form" onSubmit={create}>
          <h2>Yeni sınıf</h2>
          <label>Sınıf adı<input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} required placeholder="6-A" /></label>
          <label>
            Seviye
            <select value={grade} onChange={(e) => setGrade(Number(e.target.value))}>
              {Array.from({ length: 12 }, (_, i) => i + 1).map((g) => <option key={g} value={g}>{g}. sınıf</option>)}
            </select>
          </label>
          <ErrorBox error={error} />
          <button className="primary" type="submit" disabled={busy || !name.trim()}>Sınıf oluştur</button>
        </form>
        {cls && (
          <section aria-label={`${cls.ad} sınıfı`}>
            <h1>{cls.ad}</h1>
            <Heat cid={cls.id} tick={tick} />
            <Assignments cid={cls.id} nodes={nodes} tick={tick} onChange={() => setTick((t) => t + 1)} />
            <TeacherLessons cid={cls.id} />
            <JoinCode cid={cls.id} />
          </section>
        )}
      </main>
    </div>
  );
}
