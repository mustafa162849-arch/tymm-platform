import { useState, type FormEvent } from "react";
import { api } from "../api";
import { href } from "../router";
import { ErrorBox, Loading, percent, useAsync } from "../ui";

const ORDER = ["unutma_riski", "kuruluyor", "ustalik", "baslamadi"];

function JoinClass({ lid }: { lid: string }) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [joined, setJoined] = useState<string | null>(null);
  async function join(e: FormEvent) {
    e.preventDefault();
    if (busy || !code.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api.joinClass(lid, code.trim());
      setJoined(`${r.sinif.ad} sınıfına katıldın (${r.sinif.ogretmen}).`);
      setCode("");
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="card form" onSubmit={join}>
      <h2>Sınıfa katıl</h2>
      <label>Öğretmeninin verdiği kod<input value={code} onChange={(e) => setCode(e.target.value)} maxLength={600} /></label>
      <ErrorBox error={error} />
      {joined && <p role="status" className="ok-text">{joined}</p>}
      <button type="submit" disabled={busy || !code.trim()}>Katıl</button>
    </form>
  );
}

export function Progress({ lid }: { lid: string }) {
  const rows = useAsync(() => api.progress(lid), [lid]);
  const tasks = useAsync(() => api.assignments(lid), [lid]);
  return (
    <main>
      <h1>İlerlemem</h1>
      {rows.loading && <Loading />}
      <ErrorBox error={rows.error} onRetry={rows.reload} />
      {rows.data && (
        <ul className="map" aria-label="Konu haritası">
          {[...rows.data].sort((a, b) => ORDER.indexOf(a.durum) - ORDER.indexOf(b.durum)).map((r) => (
            <li key={r.dugum} className={`card topic s-${r.durum}`}>
              <div className="row between">
                <strong>{r.ad}</strong>
                <span className="badge">{r.etiket}</span>
              </div>
              <progress className="bar" max={100} value={Math.round((r.p ?? 0) * 100)} aria-label={`${r.ad} ustalık`} />
              <span className="muted">{percent(r.p)}</span>
            </li>
          ))}
        </ul>
      )}
      <h2>Ödevlerim</h2>
      <ErrorBox error={tasks.error} onRetry={tasks.reload} />
      {tasks.data && tasks.data.length === 0 && <p className="muted">Şu an ödevin yok.</p>}
      {tasks.data && tasks.data.length > 0 && (
        <ul className="plain">
          {tasks.data.map((a) => (
            <li key={a.id} className="card">
              <strong>{a.ad}</strong> · {a.cozulen}/{a.toplam} · {a.durum === "tamamlandi" ? "tamamlandı ✅"
                : a.durum === "gecikti" ? "gecikti" : `son gün ${new Date(a.son_gun).toLocaleDateString("tr-TR")}`}
            </li>
          ))}
        </ul>
      )}
      <JoinClass lid={lid} />
      <a className="button" href={href({ name: "soru" })}>Soru çöz</a>
    </main>
  );
}
