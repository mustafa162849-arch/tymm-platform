import { useState, type FormEvent } from "react";
import { api, type Account, type Weekly } from "../api";
import { AccountMenu, ErrorBox, Loading, VerifyBanner, percent, useAsync } from "../ui";

const CARD_ICON: Record<string, string> = {
  tekrar: "🔁", takdir: "🌟", hata_defteri: "📒", duzen: "🗓️", verimli_saat: "⏰", baslangic: "👋",
};

function Report({ gid, lid }: { gid: string; lid: string }) {
  const r = useAsync(() => api.weekly(gid, lid), [gid, lid]);
  if (r.loading) return <Loading label="Rapor hazırlanıyor…" />;
  if (r.error || !r.data) return <ErrorBox error={r.error} onRetry={r.reload} />;
  const w: Weekly = r.data;
  const c = w.calisma;
  return (
    <section aria-label={`${w.ogrenci.ad} haftalık rapor`}>
      <p className="card soft lead">{w.ozet}</p>
      <div className="stats">
        <div className="card"><strong>{c.gun}</strong><span className="muted">gün</span></div>
        <div className="card"><strong>{c.etkin_dk} dk</strong><span className="muted">etkin süre</span></div>
        <div className="card"><strong>{c.dogru}/{c.soru}</strong><span className="muted">doğru</span></div>
      </div>
      {c.gecen_hafta_dk > 0 || c.etkin_dk > 0 ? (
        <p className="muted">Geçen haftaya göre {c.degisim_dk >= 0 ? "+" : ""}{c.degisim_dk} dk.</p>
      ) : null}
      <h2>Bu hafta ne yapabilirsiniz?</h2>
      <ul className="plain">
        {w.kartlar.map((k, i) => (
          <li key={i} className="card">
            <strong><span aria-hidden="true">{CARD_ICON[k.tur] ?? "•"} </span>{k.baslik}</strong>
            <p>{k.metin}</p>
            <p className="action">👉 {k.eylem}</p>
          </li>
        ))}
      </ul>
      <h2>Konular</h2>
      <ul className="plain">
        {w.konular.length === 0 && <li className="muted">Henüz başlanmış konu yok.</li>}
        {w.konular.map((t) => (
          <li key={t.dugum} className="card row between">
            <span>{t.ad}</span>
            <span className="muted">{t.etiket} · {percent(t.p)}
              {t.haftalik_degisim != null && t.haftalik_degisim !== 0 &&
                ` (${t.haftalik_degisim > 0 ? "+" : ""}${Math.round(t.haftalik_degisim * 100)})`}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function Guardian({ account, onLogout }: { account: Account; onLogout: () => void }) {
  const kids = useAsync(() => api.children(account.id), [account.id]);
  const [pick, setPick] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const selected = pick ?? kids.data?.[0]?.id ?? null;

  async function link(e: FormEvent) {
    e.preventDefault();
    if (busy || !code.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api.linkChild(account.id, code.trim());
      setCode("");
      setPick(r.ogrenci.id);
      kids.reload();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="shell">
      <header className="top">
        <span className="brand">TYMM Veli</span>
        <AccountMenu name={account.ad} onLogout={onLogout} />
      </header>
      <main>
        <h1>Çocuğumun haftası</h1>
        <VerifyBanner account={account} required />
        {kids.loading && <Loading />}
        <ErrorBox error={kids.error} onRetry={kids.reload} />
        {kids.data && kids.data.length > 1 && (
          <div className="row" role="tablist" aria-label="Çocuklar">
            {kids.data.map((k) => (
              <button key={k.id} type="button" role="tab" aria-selected={k.id === selected}
                className={k.id === selected ? "primary" : ""} onClick={() => setPick(k.id)}>{k.ad}</button>
            ))}
          </div>
        )}
        {selected && <Report key={selected} gid={account.id} lid={selected} />}
        <form className="card form" onSubmit={link}>
          <h2>Çocuğumu bağla</h2>
          <label>
            Çocuğunuzun ekranındaki kod
            <textarea value={code} onChange={(e) => setCode(e.target.value)} rows={3} maxLength={600} required />
          </label>
          <ErrorBox error={error} />
          <button className="primary" type="submit" disabled={busy || !code.trim()}>Bağla ve onay ver</button>
          <p className="fine">Onay verdiğinizde çocuğunuzun çalışma verileri öğrenmeyi kişiselleştirmek için işlenir.</p>
        </form>
      </main>
    </div>
  );
}
