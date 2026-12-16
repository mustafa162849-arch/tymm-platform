import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, api, setToken, setUnauthorizedHandler, type Account, type Login, type NodeInfo } from "./api";
import { href, useRoute, type Route } from "./router";
import { Auth } from "./screens/Auth";
import { Diagnostic } from "./screens/Diagnostic";
import { Exam } from "./screens/Exam";
import { Feynman } from "./screens/Feynman";
import { Lesson } from "./screens/Lesson";
import { Guardian } from "./screens/Guardian";
import { GuardianGate } from "./screens/GuardianGate";
import { Practice } from "./screens/Practice";
import { Progress } from "./screens/Progress";
import { Sos } from "./screens/Sos";
import { Teacher } from "./screens/Teacher";
import { Today } from "./screens/Today";
import { clearSession, loadSession, saveSession, type Stored } from "./session";
import { VerifyEmail, ResetConfirm } from "./screens/Account";
import { AccountMenu, ErrorBox, Loading, VerifyBanner } from "./ui";

const NAV: { route: Route; label: string; icon: string }[] = [
  { route: { name: "bugun" }, label: "Bugün", icon: "🏠" },
  { route: { name: "ders", node: null }, label: "Ders", icon: "🎬" },
  { route: { name: "soru" }, label: "Soru", icon: "✏️" },
  { route: { name: "deneme", id: null }, label: "Deneme", icon: "📝" },
  { route: { name: "sos" }, label: "SOS", icon: "🆘" },
  { route: { name: "ilerleme" }, label: "İlerleme", icon: "📈" },
];

function initial(): Stored | null {
  const s = loadSession();
  setToken(s?.token ?? null);
  return s;
}

export function App() {
  const [session, setSession] = useState<Stored | null>(initial);
  const [nodes, setNodes] = useState<NodeInfo[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const route = useRoute();

  const logout = useCallback(() => {
    clearSession();
    setToken(null);
    setSession(null);
  }, []);
  useEffect(() => {
    setUnauthorizedHandler(logout);          // süresi dolan oturumda giriş ekranına dön
    return () => setUnauthorizedHandler(null);
  }, [logout]);

  const load = useCallback(() => {
    setError(null);
    api.nodes().then(setNodes, setError);
  }, []);
  useEffect(load, [load]);

  const names = useMemo(() => Object.fromEntries((nodes ?? []).map((n) => [n.id, n.ad])), [nodes]);

  const setAccount = useCallback((account: Account, token?: string) => {
    setSession((cur) => {
      const next = { token: token ?? cur?.token ?? "", account };
      if (!next.token) return cur;
      setToken(next.token);
      saveSession(next);
      return next;
    });
  }, []);
  const onLogin = (l: Login) => setAccount(l.hesap, l.token);

  // Sunucu hesabı artık tanımıyorsa (veritabanı sıfırlandı vb.) yerel oturumu temizle.
  const sid = session?.account.id;
  useEffect(() => {
    if (!sid) return;
    api.me().then((a) => setAccount(a), (e: unknown) => {
      if (e instanceof ApiError && e.status === 401) logout();
    });
  }, [sid, setAccount, logout]);

  if (route.name === "eposta-dogrula") return <VerifyEmail token={route.token} />;     // oturumsuz da açılır
  if (route.name === "sifre-sifirla") return <ResetConfirm token={route.token} />;
  if (!session) return <Auth onDone={onLogin} />;
  const account = session.account;
  if (error) return <main><ErrorBox error={error} onRetry={load} /></main>;
  if (!nodes) return <main><Loading /></main>;
  if (account.rol === "veli") return <Guardian account={account} onLogout={logout} />;
  if (account.rol === "ogretmen") return <Teacher account={account} nodes={nodes} onLogout={logout} />;
  if (!account.aktif) return <GuardianGate account={account} onActive={(a) => setAccount(a)} onLogout={logout} />;

  let screen;
  switch (route.name) {
    case "soru": screen = <Practice lid={account.id} names={names} />; break;
    case "ders": screen = <Lesson node={route.node} grade={account.sinif ?? null} lid={account.id} />; break;
    case "tani": screen = <Diagnostic lid={account.id} />; break;
    case "feynman": screen = <Feynman key={route.node ?? ""} lid={account.id} node={route.node} nodes={nodes} />; break;
    case "sos": screen = <Sos lid={account.id} />; break;
    case "deneme": screen = <Exam lid={account.id} id={route.id} nodes={nodes} grade={account.sinif ?? null} />; break;
    case "ilerleme": screen = <Progress lid={account.id} />; break;
    default: screen = <Today lid={account.id} names={names} />;
  }
  return (
    <div className="shell">
      <a className="sr-only skip" href="#icerik">İçeriğe atla</a>
      <header className="top">
        <a href={href({ name: "bugun" })} className="brand">TYMM</a>
        <AccountMenu name={`Merhaba, ${account.ad}`} onLogout={logout} />
      </header>
      {nodes.some((n) => n.taslak) && (
        <p className="draft-note" role="note">Taslak program: konular ve sorular resmî TYMM metniyle henüz uzman doğrulamasından geçmedi.</p>
      )}
      <div id="icerik"><VerifyBanner account={account} />{screen}</div>
      <nav className="tabs" aria-label="Ana menü">
        {NAV.map((n) => (
          <a key={n.route.name} href={href(n.route)} aria-current={route.name === n.route.name ? "page" : undefined}>
            <span aria-hidden="true">{n.icon}</span>{n.label}
          </a>
        ))}
      </nav>
    </div>
  );
}
