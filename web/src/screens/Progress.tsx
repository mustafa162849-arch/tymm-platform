import { api } from "../api";
import { href } from "../router";
import { ErrorBox, Loading, percent, useAsync } from "../ui";

const ORDER = ["unutma_riski", "kuruluyor", "ustalik", "baslamadi"];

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
      <a className="button" href={href({ name: "soru" })}>Soru çöz</a>
    </main>
  );
}
