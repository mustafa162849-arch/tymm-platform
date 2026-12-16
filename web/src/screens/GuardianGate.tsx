import { useEffect, useState } from "react";
import { api, type Account } from "../api";
import { ErrorBox, Loading, useAsync } from "../ui";

const POLL_MS = 5000;

/** 18 yaş altı öğrenci: veli bağlanana kadar veri işlenmez. Kod öğrenciden velisine iletilir. */
export function GuardianGate({ account, onActive, onLogout }: {
  account: Account; onActive: (a: Account) => void; onLogout: () => void;
}) {
  const code = useAsync(() => api.guardianCode(account.id), [account.id]);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    const t = setInterval(() => {
      if (document.hidden) return;
      api.me().then((a) => { if (a.aktif) onActive(a); }, () => { /* geçici hata: sonraki turda */ });
    }, POLL_MS);
    return () => clearInterval(t);
  }, [onActive]);

  async function copy() {
    if (!code.data) return;
    try {
      await navigator.clipboard.writeText(code.data.kod);
      setCopied(true);
    } catch {
      setCopied(false);       // pano izni yok: kod zaten seçilebilir metin olarak görünüyor
    }
  }

  return (
    <main className="narrow">
      <h1>Velinin onayı gerekiyor</h1>
      <p className="lead">{account.ad}, başlamadan önce velinin bir hesap açıp aşağıdaki kodu girmesi gerekiyor.</p>
      <div className="card">
        <ol>
          <li>Velin <strong>Veli</strong> olarak kayıt olur.</li>
          <li>“Çocuğumu bağla” alanına bu kodu yapıştırır.</li>
          <li>Onaylandığında bu sayfa kendiliğinden açılır.</li>
        </ol>
        {code.loading && <Loading />}
        <ErrorBox error={code.error} onRetry={code.reload} />
        {code.data && (
          <>
            <textarea readOnly className="code" rows={4} value={code.data.kod} aria-label="Veli bağlantı kodu"
              onFocus={(e) => e.currentTarget.select()} />
            <button type="button" onClick={copy}>{copied ? "Kopyalandı ✓" : "Kodu kopyala"}</button>
            <p className="fine">Kod {code.data.gun} gün geçerlidir. Yalnız velinle paylaş.</p>
          </>
        )}
        <button className="link" type="button" onClick={onLogout}>Çıkış yap</button>
      </div>
    </main>
  );
}
