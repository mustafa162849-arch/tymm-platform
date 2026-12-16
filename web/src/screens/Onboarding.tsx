import { useState, type FormEvent } from "react";
import { api } from "../api";
import type { Profile } from "../session";
import { ErrorBox } from "../ui";

const THIS_YEAR = new Date().getFullYear();

export function Onboarding({ onDone }: { onDone: (p: Profile) => void }) {
  const [name, setName] = useState("");
  const [grade, setGrade] = useState(6);
  const [birth, setBirth] = useState(THIS_YEAR - 12);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api.createLearner(name.trim(), grade, birth);
      onDone({ id: r.id, name: name.trim(), grade, active: r.status === "aktif" });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="narrow">
      <h1>Merhaba! 👋</h1>
      <p className="lead">Sana özel bir çalışma planı kuralım. Önce kısa bir tanışma.</p>
      <form className="card form" onSubmit={submit}>
        <label>
          Adın
          <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={80} autoComplete="given-name" />
        </label>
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
        <ErrorBox error={error} />
        <button className="primary" type="submit" disabled={busy || !name.trim()}>
          {busy ? "Kaydediliyor…" : "Başla"}
        </button>
        <p className="fine">18 yaşından küçüksen verilerin velin onay verene kadar işlenmez (KVKK).</p>
      </form>
    </main>
  );
}

export function GuardianGate({ profile, onApproved, onReset }: {
  profile: Profile; onApproved: (p: Profile) => void; onReset: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [confirm, setConfirm] = useState(false);

  async function approve() {
    setBusy(true);
    setError(null);
    try {
      await api.approveGuardian(profile.id);
      onApproved({ ...profile, active: true });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="narrow">
      <h1>Velinin onayı gerekiyor</h1>
      <p className="lead">{profile.name}, başlamadan önce velinin bu ekranı görüp onay vermesi gerekiyor.</p>
      <div className="card">
        <p>Onay verildiğinde çalışma verileri yalnız öğrenmeyi kişiselleştirmek için işlenir; reklam ya da
          üçüncü taraflarla paylaşım yoktur. Veli haftalık rapora kendi bağlantısından ulaşır.</p>
        <label className="check">
          <input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />
          Ben bu öğrencinin velisiyim ve onay veriyorum.
        </label>
        <ErrorBox error={error} />
        <button className="primary" type="button" disabled={!confirm || busy} onClick={approve}>
          {busy ? "Onaylanıyor…" : "Onayla ve başla"}
        </button>
        <button className="link" type="button" onClick={onReset}>Farklı bir hesapla başla</button>
      </div>
    </main>
  );
}
