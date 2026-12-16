import { useEffect, useState, type FormEvent } from "react";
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

function Premium({ gid, lid }: { gid: string; lid: string }) {
  const plans = useAsync(() => api.plans(), []);
  const ent = useAsync(() => api.childEntitlement(gid, lid), [gid, lid]);
  const [plan, setPlan] = useState("");
  const [phone, setPhone] = useState("");
  const [address, setAddress] = useState("");
  const [frame, setFrame] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const { reload } = ent;

  // Ödeme penceresi açıkken onay (PayTR bildirimi sunucuya düşer) gelene kadar yokla.
  useEffect(() => {
    if (!frame) return;
    const t = setInterval(reload, 3000);
    return () => clearInterval(t);
  }, [frame, reload]);
  useEffect(() => { if (ent.data?.aktif) setFrame(null); }, [ent.data?.aktif]);

  if (plans.loading || ent.loading && !ent.data) return null;
  if (!plans.data?.odeme_hazir) return null;
  if (ent.data?.aktif) {
    return (
      <section className="card accent" aria-label="Abonelik">
        <strong>TYMM Plus aktif ✓</strong>
        <p className="muted">Bitiş: {new Date(ent.data.bitis ?? "").toLocaleDateString("tr-TR")}</p>
      </section>
    );
  }
  const chosen = plan || plans.data.planlar[0]?.kod || "";

  async function pay(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api.checkout(gid, lid, chosen, phone, address);
      setFrame(r.odeme_adresi);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label="Abonelik">
      {frame ? (
        <div className="card">
          <p className="muted" role="status">Ödemeyi aşağıda tamamla; onay gelince bu ekran kendiliğinden güncellenir.</p>
          <iframe title="Güvenli ödeme" src={frame} className="payframe" />
          <button type="button" className="link" onClick={() => setFrame(null)}>Vazgeç</button>
        </div>
      ) : (
        <form className="card form" onSubmit={pay}>
          <h2>TYMM Plus</h2>
          <p className="muted">
            Ücretsiz planda günde {plans.data.ucretsiz_gunluk_soru ?? "sınırlı"} soru; Plus ile sınırsız çalışma.
            {plans.data.test_modu && " (Test modu: gerçek ödeme alınmaz.)"}
          </p>
          <label>
            Plan
            <select value={chosen} onChange={(e) => setPlan(e.target.value)}>
              {plans.data.planlar.map((p) => <option key={p.kod} value={p.kod}>{p.ad} — {p.tutar_tl} TL</option>)}
            </select>
          </label>
          <label>Telefon<input type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} required autoComplete="tel" placeholder="05xx xxx xx xx" /></label>
          <label>Fatura adresi<textarea value={address} onChange={(e) => setAddress(e.target.value)} rows={2} minLength={10} maxLength={200} required autoComplete="street-address" /></label>
          <ErrorBox error={error} />
          <button className="primary" type="submit" disabled={busy}>Ödemeye geç</button>
          <p className="fine">Kart bilgilerin bize ulaşmaz; ödeme PayTR güvenli sayfasında alınır.</p>
        </form>
      )}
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
        {selected && <Premium key={`p${selected}`} gid={account.id} lid={selected} />}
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
