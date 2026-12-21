import { useEffect, useState, type ReactNode } from "react";
import { PinDialog } from "./PinDialog";
import type { SessionState } from "../../app/main";
import { readDevelopmentStatus, type DevelopmentStatus } from "../../services/developmentStatus";

const left = [
  ["Power", "battery"], ["Computing", "cpu"], ["Storage", "storage"],
  ["Communication", "radio"], ["Motion", "motion"],
] as const;
const right = [
  ["Inspection cameras", "camera"], ["Navigation camera", "camera"], ["Lighting", "light"],
  ["LiDAR", "lidar"], ["Navigation", "nav"],
] as const;

const symbols: Record<string, ReactNode> = {
  battery: <><rect x="4" y="9" width="25" height="18" rx="3"/><path d="M29 15h3v6h-3M9 18h6m-3-3v6M20 18h5"/></>,
  cpu: <><rect x="8" y="8" width="20" height="20" rx="3"/><rect x="13" y="13" width="10" height="10"/><path d="M13 3v5m10-5v5M13 28v5m10-5v5M3 13h5m-5 10h5m25-10h-5m5 10h-5"/></>,
  storage: <><rect x="5" y="8" width="26" height="20" rx="3"/><path d="M5 21h26m-6 3h2"/></>,
  radio: <><path d="M4 13a21 21 0 0 1 28 0M9 19a13 13 0 0 1 18 0m-13 6a5 5 0 0 1 8 0"/><circle cx="18" cy="30" r="1"/></>,
  motion: <><circle cx="18" cy="18" r="13"/><circle cx="18" cy="18" r="4"/><path d="M18 5v9m0 8v9M5 18h9m8 0h9"/></>,
  camera: <><rect x="4" y="10" width="28" height="21" rx="3"/><path d="M10 10l3-5h10l3 5"/><circle cx="18" cy="20" r="6"/></>,
  light: <><circle cx="18" cy="15" r="8"/><path d="M13 23v4h10v-4m-9 7h8M18 1v3M4 15h3m22 0h3M6 4l4 4m20-4-4 4"/></>,
  lidar: <><circle cx="18" cy="18" r="12"/><circle cx="18" cy="18" r="6"/><path d="M18 2v16l12 9"/></>,
  nav: <><circle cx="18" cy="18" r="14"/><path d="m23 10-3 10-8 6 3-10z"/></>,
};

function Subsystem({ label, kind }: { label: string; kind: string }) {
  return <div className="subsystem" title={label + ": UNKNOWN"} aria-label={label + ": UNKNOWN"} role="img">
    <svg viewBox="0 0 36 36" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">{symbols[kind]}</svg>
    <span className="unknown" aria-hidden="true">?</span>
  </div>;
}

export function StartupScreen({ session,pending,workAllowed,logoutRequested,message,pinOpen,onLogin,onPin,onCancelPin,onRetry,onComputing,onMain,onLogout }: {
  session:SessionState; pending:boolean; workAllowed:boolean; logoutRequested:boolean; message:string; pinOpen:boolean;
  onLogin:()=>void; onPin:(pin:string)=>void; onCancelPin:()=>void; onRetry:()=>void;
  onComputing:()=>void; onMain:()=>void; onLogout?:()=>void;
}) {
  const authorized=workAllowed;
  const [status, setStatus] = useState<DevelopmentStatus | null>(null);
  const [settings, setSettings] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if(!authorized){setStatus(null);return;}
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    let active: AbortController | undefined;
    async function check() {
      const controller = new AbortController();
      active = controller;
      const timeout = setTimeout(() => controller.abort(), 2500);
      try {
        const result = await readDevelopmentStatus(controller.signal);
        if (!stopped) setStatus(result);
      } catch {
        if (!stopped) setStatus(null);
      } finally {
        clearTimeout(timeout);
        if (!stopped) timer = setTimeout(check, 2000);
      }
    }
    void check();
    return () => { stopped = true; clearTimeout(timer); active?.abort(); };
  }, [attempt,authorized]);

  return <main className="startup">
    <header className="brand"><h1>YORIK</h1><p>BLADE INSPECTION SYSTEM</p></header>
    <section className="visual" aria-label="Robot overview">
      <div className="subsystems">{left.map(([label, kind]) => <Subsystem key={label} label={label} kind={kind}/>)}</div>
      <div className="opening-sign">
        <div className="opening-stripe" aria-hidden="true"/>
        <div className="opening-copy">
          <h2>OPENING SOON</h2>
          <p>Some assembly required.</p>
        </div>
        <div className="opening-stripe" aria-hidden="true"/>
      </div>
      <div className="subsystems">{right.map(([label, kind]) => <Subsystem key={label} label={label} kind={kind}/>)}</div>
    </section>
    <h2 className="identity">YORIK-A</h2>
    <section className="connection" aria-live="polite">
      <div className={authorized?"link available":session==="AUTH_REQUIRED"?"link awaiting":"link searching"} aria-hidden="true">{authorized?"✓":session==="AUTH_REQUIRED"?"?":"·"}</div>
      <h3>{logoutRequested?"LOGOUT NOT CONFIRMED":session==="AUTH_REQUIRED"?"AUTHENTICATION REQUIRED":session==="AUTHENTICATED"?"DEVELOPMENT SESSION AUTHENTICATED":session==="LOCAL_PREVIEW"?"LOCAL DEVELOPMENT PREVIEW":session==="CHECKING"?"CHECKING CONNECTION":"WAITING FOR BACKEND"}</h3>
      <p>{logoutRequested?"Working screens locked · Retry logout when reachable":authorized?"Preview only · Robot state unknown · No control":session==="AUTH_REQUIRED"?"Backend reachable · Login to continue":"Retrying local development connection…"}</p>
    </section>
    <footer><span>HUD-00 · 0.1.0-dev</span><div className="startup-actions">
      <button type="button" disabled={session!=="AUTH_REQUIRED"||pending} onClick={()=>{setSettings(false);onLogin();}}>Login</button>
      <button type="button" disabled={!onLogout||pending} onClick={onLogout}>Logout</button>
      <button type="button" disabled={pinOpen||pending} onClick={()=>setSettings(true)}>Connection Settings</button>
      {authorized&&<><button type="button" disabled={pending} onClick={onMain}>Main HUD</button><button type="button" disabled={pending} onClick={onComputing}>System Status</button></>}
    </div></footer>
    {message&&!pinOpen&&<div role="status" className="session-notice">{message}</div>}
    {pinOpen&&<PinDialog pending={pending} message={message} onSubmit={onPin} onClose={onCancelPin}/>}
    {settings && !pinOpen && <div className="overlay" onClick={() => setSettings(false)}>
      <section className="dialog" role="dialog" aria-modal="true" aria-labelledby="dialog-title" onClick={e => e.stopPropagation()}>
        <h2 id="dialog-title">Connection Settings</h2>
        <p>Development preview. Robot registration, operational roles and control are not implemented.</p>
        <dl><dt>Backend</dt><dd>{authorized?status?.backend_version??"Unavailable":session==="AUTH_REQUIRED"?"Reachable · login required":"Unavailable"}</dd><dt>Session</dt><dd>{session}</dd><dt>Robot state</dt><dd>UNKNOWN</dd><dt>Control</dt><dd>Not available</dd></dl>
        <div className="actions"><button type="button" onClick={() => {setAttempt(n => n + 1);onRetry();}}>Retry</button><button type="button" onClick={() => setSettings(false)}>Close</button></div>
      </section>
    </div>}
  </main>;
}
