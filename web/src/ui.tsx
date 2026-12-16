import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api, type Account } from "./api";

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  if (!error) return null;
  const msg = error instanceof ApiError ? error.message : "Bir şeyler ters gitti. Sayfayı yenileyip tekrar dene.";
  return (
    <div className="error" role="alert">
      <span>{msg}</span>
      {onRetry && <button type="button" className="link" onClick={onRetry}>Tekrar dene</button>}
    </div>
  );
}

export function Loading({ label = "Yükleniyor…" }: { label?: string }) {
  return <p className="muted" role="status" aria-live="polite">{label}</p>;
}

/** Async veri yükleme: yarış koşulunda eski yanıt yeni yanıtın üstüne yazılmaz. */
export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [state, setState] = useState<{ data: T | null; error: unknown; loading: boolean }>({ data: null, error: null, loading: true });
  const seq = useRef(0);
  const run = useCallback(() => {
    const n = ++seq.current;
    setState((s) => ({ ...s, loading: true, error: null }));
    fn().then(
      (data) => { if (n === seq.current) setState({ data, error: null, loading: false }); },
      (error: unknown) => { if (n === seq.current) setState({ data: null, error, loading: false }); },
    );
  }, deps);
  useEffect(run, [run]);
  return { ...state, reload: run, setData: (d: T) => setState({ data: d, error: null, loading: false }) };
}

export function percent(p: number | null | undefined): string {
  return p == null ? "–" : `%${Math.round(p * 100)}`;
}

/** Başlıktaki hesap alanı: çıkış ve "tüm cihazlardan çık" (sunucuda tüm oturumları iptal eder). */
export function AccountMenu({ name, onLogout }: { name: string; onLogout: () => void }) {
  return (
    <span className="account">
      <span className="muted">{name}</span>{" "}
      <button className="link" type="button" onClick={onLogout}>Çıkış</button>
      <button className="link" type="button" title="Bu hesaptaki tüm oturumları kapatır"
        onClick={() => { api.logoutAll().catch(() => undefined).finally(onLogout); }}>Tüm cihazlardan çık</button>
    </span>
  );
}

/** E-posta doğrulanmadıysa uyarı; gönderim tekrar istenebilir. `required` ise işlem engelli olduğu belirtilir. */
export function VerifyBanner({ account, required = false }: { account: Account; required?: boolean }) {
  const [state, setState] = useState<"idle" | "sent" | "error">("idle");
  const [msg, setMsg] = useState("");
  if (account.eposta_dogrulandi !== false) return null;
  return (
    <div className="card soft" role="status">
      <strong>E-postanı doğrula.</strong>{" "}
      {required ? "Çocuğunu bağlamak için gerekli. " : ""}
      Kayıtta gönderdiğimiz bağlantıya tıkla.
      <div className="row">
        <button type="button" disabled={state === "sent"} onClick={() => {
          api.verifySend().then((r) => { setState("sent"); setMsg(r.mesaj ?? "Gönderildi."); },
            (e: unknown) => { setState("error"); setMsg(e instanceof ApiError ? e.message : "Gönderilemedi."); });
        }}>{state === "sent" ? "Gönderildi ✓" : "Bağlantıyı tekrar gönder"}</button>
        {msg && <span className={state === "error" ? "muted" : "ok-text"}>{msg}</span>}
      </div>
    </div>
  );
}
