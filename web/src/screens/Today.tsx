import { useState } from "react";
import { api, type PlanTask } from "../api";
import { href } from "../router";
import { StudentLessons } from "./Live";
import { ErrorBox, Loading, useAsync } from "../ui";

const KIND: Record<string, { label: string; icon: string }> = {
  tekrar: { label: "Tekrar", icon: "🔁" },
  hata_defteri: { label: "Hata defteri", icon: "📒" },
  yeni_konu: { label: "Yeni konu", icon: "🌱" },
  feynman: { label: "Bana öğret", icon: "🎓" },
  deneme: { label: "Deneme", icon: "📝" },
};

function taskHref(t: PlanTask): string {
  if (t.tur === "deneme") return href({ name: "deneme", id: null });
  return t.tur === "feynman" ? href({ name: "feynman", node: t.dugum }) : href({ name: "soru" });
}

export function Today({ lid, names }: { lid: string; names: Record<string, string> }) {
  const [minutes, setMinutes] = useState(40);
  const plan = useAsync(() => api.plan(lid, minutes), [lid, minutes]);
  const tasks = useAsync(() => api.assignments(lid), [lid]);
  const pending = (tasks.data ?? []).filter((a) => a.durum !== "tamamlandi");

  return (
    <main>
      <h1>Bugün</h1>
      <div className="row">
        <label className="inline">
          Bugün ne kadar vaktin var?
          <select value={minutes} onChange={(e) => setMinutes(Number(e.target.value))}>
            {[10, 20, 40, 60, 90].map((m) => <option key={m} value={m}>{m} dk</option>)}
          </select>
        </label>
      </div>

      <StudentLessons lid={lid} />

      {pending.length > 0 && (
        <section className="card accent" aria-label="Ödevler">
          <h2>Öğretmeninden {pending.length} ödev</h2>
          <ul className="plain">
            {pending.map((a) => (
              <li key={a.id}>{a.ad}: {a.cozulen}/{a.toplam} soru · son gün {new Date(a.son_gun).toLocaleDateString("tr-TR")}
                {a.durum === "gecikti" && <span className="badge warn">gecikti</span>}</li>
            ))}
          </ul>
          <a className="primary button" href={href({ name: "soru" })}>Ödeve başla</a>
        </section>
      )}

      {plan.loading && <Loading />}
      <ErrorBox error={plan.error} onRetry={plan.reload} />
      {plan.data && (
        <>
          {plan.data.yeniden_baslat && (
            <p className="card soft" role="note">👋 {plan.data.yeniden_baslat.neden}</p>
          )}
          {plan.data.gorevler.length === 0 ? (
            <div className="card">
              <p>Bugün için bekleyen görev yok. İstersen seviyeni görmek için kısa bir tanılama yap.</p>
              <a className="primary button" href={href({ name: "tani" })}>Tanılamaya başla</a>
            </div>
          ) : (
            <ol className="tasks">
              {plan.data.gorevler.map((t, i) => {
                const k = KIND[t.tur] ?? { label: t.tur, icon: "•" };
                return (
                  <li key={`${t.tur}-${t.dugum}-${i}`} className="card task">
                    <span className="icon" aria-hidden="true">{k.icon}</span>
                    <div>
                      <strong>{k.label}{t.dugum ? `: ${names[t.dugum] ?? t.dugum}` : ""}</strong>
                      <p className="muted">{t.dk} dk · {t.neden}</p>
                    </div>
                    <span className="actions">
                      {t.tur === "yeni_konu" && t.dugum && (
                        <a className="button" href={href({ name: "ders", node: t.dugum })} aria-label={`${names[t.dugum] ?? t.dugum} dersini izle`}>Dersi izle</a>
                      )}
                      <a className="button" href={taskHref(t)} aria-label={`${k.label} görevine başla`}>Başla</a>
                    </span>
                  </li>
                );
              })}
            </ol>
          )}
          {plan.data.ertelenen > 0 && <p className="muted">{plan.data.ertelenen} görev yarına kaydırıldı: {plan.data.not}</p>}
        </>
      )}
    </main>
  );
}
