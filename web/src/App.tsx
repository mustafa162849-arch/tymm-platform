import { useEffect, useMemo, useState } from "react";
import { ApiError, api, type NodeInfo } from "./api";
import { href, useRoute, type Route } from "./router";
import { Diagnostic } from "./screens/Diagnostic";
import { Feynman } from "./screens/Feynman";
import { GuardianGate, Onboarding } from "./screens/Onboarding";
import { Practice } from "./screens/Practice";
import { Progress } from "./screens/Progress";
import { Sos } from "./screens/Sos";
import { Today } from "./screens/Today";
import { clearProfile, loadProfile, saveProfile, type Profile } from "./session";
import { ErrorBox, Loading } from "./ui";

const NAV: { route: Route; label: string; icon: string }[] = [
  { route: { name: "bugun" }, label: "Bugün", icon: "🏠" },
  { route: { name: "soru" }, label: "Soru", icon: "✏️" },
  { route: { name: "sos" }, label: "SOS", icon: "🆘" },
  { route: { name: "ilerleme" }, label: "İlerleme", icon: "📈" },
];

export function App() {
  const [profile, setProfile] = useState<Profile | null>(() => loadProfile());
  const [nodes, setNodes] = useState<NodeInfo[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const route = useRoute();

  useEffect(() => {
    api.nodes().then(setNodes, setError);
  }, []);

  const names = useMemo(() => Object.fromEntries((nodes ?? []).map((n) => [n.id, n.ad])), [nodes]);

  function update(p: Profile | null) {
    if (p) saveProfile(p);
    else clearProfile();
    setProfile(p);
  }

  // Sunucu öğrenciyi tanımıyorsa (veritabanı sıfırlandı vb.) yerel profili temizle.
  useEffect(() => {
    if (!profile?.active) return;
    api.progress(profile.id).catch((e: unknown) => {
      if (e instanceof ApiError && e.status === 404) update(null);
      if (e instanceof ApiError && e.status === 403) update({ ...profile, active: false });
    });
    // yalnız profil kimliği değişince
  }, [profile?.id]);

  if (!profile) return <Onboarding onDone={update} />;
  if (!profile.active) return <GuardianGate profile={profile} onApproved={update} onReset={() => update(null)} />;
  if (error) return <main><ErrorBox error={error} onRetry={() => { setError(null); api.nodes().then(setNodes, setError); }} /></main>;
  if (!nodes) return <main><Loading /></main>;

  let screen;
  switch (route.name) {
    case "soru": screen = <Practice lid={profile.id} names={names} />; break;
    case "tani": screen = <Diagnostic lid={profile.id} />; break;
    case "feynman": screen = <Feynman key={route.node ?? ""} lid={profile.id} node={route.node} nodes={nodes} />; break;
    case "sos": screen = <Sos lid={profile.id} />; break;
    case "ilerleme": screen = <Progress lid={profile.id} />; break;
    default: screen = <Today lid={profile.id} names={names} />;
  }
  return (
    <div className="shell">
      <a className="sr-only skip" href="#icerik">İçeriğe atla</a>
      <header className="top">
        <a href={href({ name: "bugun" })} className="brand">TYMM</a>
        <span className="muted">Merhaba, {profile.name}</span>
      </header>
      <div id="icerik">{screen}</div>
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
