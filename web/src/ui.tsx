import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "./api";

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
