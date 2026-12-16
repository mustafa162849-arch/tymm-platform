import { useEffect, useState, type FormEvent } from "react";
import { api } from "../api";
import { ErrorBox, Loading } from "../ui";

const GO_HOME = "#/";

/** Hash'i sıfırlayıp sayfayı yeniler: hesap bilgisi (doğrulama durumu vb.) sunucudan taze okunur. */
function goHome(e: { preventDefault(): void }) {
  e.preventDefault();
  window.location.hash = GO_HOME;
  window.location.reload();
}

/** E-postadaki doğrulama bağlantısı: #/eposta-dogrula?t=... */
export function VerifyEmail({ token }: { token: string }) {
  const [state, setState] = useState<"bekle" | "tamam" | "hata">("bekle");
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    api.verifyConfirm(token).then(() => setState("tamam"), (e: unknown) => { setError(e); setState("hata"); });
  }, [token]);
  return (
    <main className="narrow">
      <h1>E-posta doğrulama</h1>
      <div className="card">
        {state === "bekle" && <Loading label="Doğrulanıyor…" />}
        {state === "tamam" && <p role="status" className="ok-text">E-postan doğrulandı ✓</p>}
        <ErrorBox error={error} />
        <a className="button" href={GO_HOME} onClick={goHome}>Uygulamaya dön</a>
      </div>
    </main>
  );
}

/** Parola sıfırlama isteği (giriş ekranından) ve e-postadaki bağlantıyla yeni parola. */
export function ResetRequest({ onBack }: { onBack: () => void }) {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      setDone((await api.resetRequest(email.trim())).mesaj);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="narrow">
      <h1>Parolamı unuttum</h1>
      <form className="card form" onSubmit={submit}>
        <label>E-posta<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required maxLength={254} /></label>
        <ErrorBox error={error} />
        {done && <p role="status" className="ok-text">{done}</p>}
        <button className="primary" type="submit" disabled={busy || !email.trim()}>Sıfırlama bağlantısı gönder</button>
        <button className="link" type="button" onClick={onBack}>Girişe dön</button>
      </form>
    </main>
  );
}

export function ResetConfirm({ token }: { token: string }) {
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const [ok, setOk] = useState(false);
  const [error, setError] = useState<unknown>(null);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await api.resetConfirm(token, pw);
      setOk(true);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="narrow">
      <h1>Yeni parola</h1>
      {ok ? (
        <div className="card">
          <p role="status" className="ok-text">Parolan değişti. Tüm eski oturumlar kapatıldı.</p>
          <a className="primary button" href={GO_HOME} onClick={goHome}>Giriş yap</a>
        </div>
      ) : (
        <form className="card form" onSubmit={submit}>
          <label>
            Yeni parola
            <input type="password" value={pw} onChange={(e) => setPw(e.target.value)} required minLength={10} maxLength={128}
              autoComplete="new-password" />
          </label>
          <p className="fine">En az 10 karakter; tahmin edilmesi kolay olmasın.</p>
          <ErrorBox error={error} />
          <button className="primary" type="submit" disabled={busy || pw.length < 10}>Parolayı değiştir</button>
        </form>
      )}
    </main>
  );
}
