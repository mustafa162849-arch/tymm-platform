import { useState, type FormEvent } from "react";
import { api, type Login, type Role } from "../api";
import { ErrorBox } from "../ui";
import { ResetRequest } from "./Account";

const THIS_YEAR = new Date().getFullYear();
const ROLE_LABEL: Record<Role, string> = { ogrenci: "Öğrenci", veli: "Veli", ogretmen: "Öğretmen" };

export function Auth({ onDone }: { onDone: (l: Login) => void }) {
  const [mode, setMode] = useState<"giris" | "kayit">("giris");
  const [role, setRole] = useState<Role>("ogrenci");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [grade, setGrade] = useState(6);
  const [birth, setBirth] = useState(THIS_YEAR - 12);
  const [invite, setInvite] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [forgot, setForgot] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      if (mode === "giris") {
        onDone(await api.login(email.trim(), password));
      } else {
        onDone(await api.register({
          role, email: email.trim(), password, name: name.trim(),
          ...(role === "ogrenci" ? { grade, birth_year: birth } : {}),
          ...(role === "ogretmen" ? { invite } : {}),
        }));
      }
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  if (forgot) return <ResetRequest onBack={() => setForgot(false)} />;
  return (
    <main className="narrow">
      <h1>{mode === "giris" ? "Giriş yap" : "Hesap oluştur"}</h1>
      <form className="card form" onSubmit={submit}>
        {mode === "kayit" && (
          <>
            <fieldset className="roles">
              <legend>Ben bir…</legend>
              {(Object.keys(ROLE_LABEL) as Role[]).map((r) => (
                <label key={r} className="check">
                  <input type="radio" name="rol" checked={role === r} onChange={() => setRole(r)} /> {ROLE_LABEL[r]}
                </label>
              ))}
            </fieldset>
            <label>
              Adın
              <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={80} autoComplete="name" />
            </label>
          </>
        )}
        <label>
          E-posta
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required maxLength={254} autoComplete="email" />
        </label>
        <label>
          Parola
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required maxLength={128}
            minLength={mode === "kayit" ? 10 : undefined} autoComplete={mode === "giris" ? "current-password" : "new-password"} />
        </label>
        {mode === "kayit" && <p className="fine">En az 10 karakter; tahmin edilmesi kolay olmasın.</p>}
        {mode === "kayit" && role === "ogrenci" && (
          <>
            <label>
              Sınıfın
              <select value={grade} onChange={(e) => setGrade(Number(e.target.value))}>
                {Array.from({ length: 12 }, (_, i) => i + 1).map((g) => <option key={g} value={g}>{g}. sınıf</option>)}
              </select>
            </label>
            <label>
              Doğum yılın
              <input type="number" min={THIS_YEAR - 80} max={THIS_YEAR - 4} value={birth}
                onChange={(e) => setBirth(Number(e.target.value))} required />
            </label>
            <p className="fine">18 yaşından küçüksen verilerin velin onay verene kadar işlenmez (KVKK).</p>
          </>
        )}
        {mode === "kayit" && role === "ogretmen" && (
          <label>
            Davet kodu
            <input value={invite} onChange={(e) => setInvite(e.target.value)} required maxLength={200} autoComplete="off" />
          </label>
        )}
        <ErrorBox error={error} />
        <button className="primary" type="submit" disabled={busy}>
          {busy ? "Bekleyin…" : mode === "giris" ? "Giriş yap" : "Kayıt ol"}
        </button>
        {mode === "giris" && <button className="link" type="button" onClick={() => setForgot(true)}>Parolamı unuttum</button>}
        <button className="link" type="button" onClick={() => { setMode(mode === "giris" ? "kayit" : "giris"); setError(null); }}>
          {mode === "giris" ? "Hesabın yok mu? Kayıt ol" : "Zaten hesabın var mı? Giriş yap"}
        </button>
      </form>
    </main>
  );
}
