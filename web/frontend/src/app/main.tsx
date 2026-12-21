import { StrictMode, useEffect, useRef, useState, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import { StartupScreen } from "../screens/startup/StartupScreen";
import { SystemStatusScreen } from "../screens/system_status/SystemStatusScreen";
import { MainHUD, initialTestMission, type TestMission } from "../screens/main_hud/MainHUD";
import { LightingControl, initialLightingDraft, type LightingDraft } from "../screens/lighting_control/LightingControl";
import type { StatusTab } from "../screens/system_status/StatusWidgets";
import "../styles/startup.css";
import "../styles/system-status.css";
import "../styles/working-hud.css";

type WorkScreen = "startup" | "status" | "main" | "lighting";
type SessionState = "LOCAL_PREVIEW" | "AUTHENTICATED" | "AUTH_REQUIRED" | "CHECKING" | "UNAVAILABLE";
const sessionPath = "/api/v1/development/session";

async function sessionRequest(path: string, init: RequestInit = {}) {
  const res = await fetch(sessionPath + path, { ...init, cache: "no-store", credentials: "same-origin" });
  const result = await res.json() as { state?: string; hardware_dispatch?: boolean };
  if (result.hardware_dispatch !== false) throw new Error("Unexpected preview response");
  return { ok: res.ok, state: result.state };
}

function App() {
  const [session, setSession] = useState<SessionState>("CHECKING");
  const [screen, setScreen] = useState<WorkScreen>("startup");
  const [statusReturn, setStatusReturn] = useState<WorkScreen>("startup");
  const [mission, setMission] = useState<TestMission>(initialTestMission);
  const [lighting, setLighting] = useState<LightingDraft>(initialLightingDraft);
  const [statusTab, setStatusTab] = useState<StatusTab>("Overview");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState("");
  const [pending, setPending] = useState(false);
  const action = useRef(false);
  const generation = useRef(0);

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    let controller: AbortController | undefined;
    async function check() {
      const current = generation.current;
      if (!action.current) {
        controller = new AbortController();
        const timeout = setTimeout(() => controller?.abort(), 2500);
        try {
          const result = await sessionRequest("", { signal: controller.signal });
          if (!stopped && current === generation.current && !action.current) {
            if (!result.ok || !["LOCAL_PREVIEW", "AUTHENTICATED", "AUTH_REQUIRED"].includes(result.state ?? "")) {
              throw new Error("Session unavailable");
            }
            setSession(result.state as SessionState);
            if (result.state === "AUTH_REQUIRED") { setScreen("startup"); setStatusTab("Overview"); setMission(initialTestMission); setLighting(initialLightingDraft); }
          }
        } catch {
          if (!stopped && current === generation.current && !action.current) { setSession("UNAVAILABLE"); setMission(initialTestMission); }
        } finally {
          clearTimeout(timeout);
        }
      }
      if (!stopped) timer = setTimeout(check, 2000);
    }
    void check();
    return () => { stopped = true; clearTimeout(timer); controller?.abort(); };
  }, []);

  async function changeSession(path: "/login" | "/logout", secret?: string) {
    if (action.current) return;
    generation.current++;
    action.current = true;
    setPending(true);
    setMessage("");
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 5000);
    try {
      const result = await sessionRequest(path, {
        method: "POST", signal: controller.signal,
        ...(secret === undefined ? {} : {
          headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password: secret }),
        }),
      });
      if (result.ok && result.state === (path === "/login" ? "AUTHENTICATED" : "AUTH_REQUIRED")) {
        setSession(path === "/login" ? "AUTHENTICATED" : "AUTH_REQUIRED");
        setScreen("startup");
        setStatusTab("Overview");
        setMission(initialTestMission);
        setLighting(initialLightingDraft);
      } else {
        setMessage(result.state === "RETRY_LATER" ? "Wait a moment and retry." :
          result.state === "SESSION_LIMIT" ? "Development session limit reached." :
          result.state === "AUTH_REQUIRED" ? "Incorrect password." : "Request not accepted.");
      }
    } catch { setMessage("Request not confirmed. Checking connection…"); }
    finally { clearTimeout(timeout); action.current = false; setPending(false); }
  }

  function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const secret = password;
    setPassword("");
    void changeSession("/login", secret);
  }
  function openStatus(tab: StatusTab) { setStatusReturn(screen); setStatusTab(tab); setScreen("status"); }
  const logout = session === "AUTHENTICATED" ? () => { void changeSession("/logout"); } : undefined;
  if (session === "AUTHENTICATED" || session === "LOCAL_PREVIEW") {
    return <>
      {screen === "status" && <SystemStatusScreen tab={statusTab} onTab={setStatusTab} onBack={() => setScreen(statusReturn)} onLogout={logout} />}
      {screen === "startup" && <StartupScreen onMain={() => setScreen("main")} onComputing={() => openStatus(statusTab)} onLogout={logout} />}
      {screen === "main" && <MainHUD mission={mission} onChange={setMission} onStatus={openStatus} onLighting={() => setScreen("lighting")} onStartup={() => setScreen("startup")} onLogout={logout} />}
      {screen === "lighting" && <LightingControl draft={lighting} onDraft={setLighting} mission={mission} onMission={setMission} onBack={() => setScreen("main")} onStatus={openStatus} onStartup={() => setScreen("startup")} onLogout={logout} />}
      {message && <div role="status" className="session-notice">{message}</div>}
    </>;
  }
  return <main className="auth-screen">
    <section className="dialog">
      <h2>YORIK-A · Development</h2>
      {session === "AUTH_REQUIRED" ? <form className="login-form" onSubmit={login}>
        <p>Read-only development access. No robot control.</p>
        <label htmlFor="preview-password">Password</label>
        <input id="preview-password" type="password" autoComplete="current-password"
          required maxLength={128} value={password} onChange={e => setPassword(e.target.value)} />
        <button type="submit" disabled={pending || !password}>{pending ? "Signing in…" : "Sign in"}</button>
      </form> : <p>{session === "CHECKING" ? "Checking connection…" : "Connection unavailable. Retrying…"}</p>}
      {message && <p role="status">{message}</p>}
    </section>
  </main>;
}

const root = document.getElementById("root");
if (!root) throw new Error("Missing application root");
createRoot(root).render(<StrictMode><App /></StrictMode>);
