import { StrictMode, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { StartupScreen } from "../screens/startup/StartupScreen";
import { SystemStatusScreen } from "../screens/system_status/SystemStatusScreen";
import { MainHUD, initialTestMission, type TestMission } from "../screens/main_hud/MainHUD";
import { LightingControl, initialLightingDraft, type LightingDraft } from "../screens/lighting_control/LightingControl";
import { InspectionSetup, blankSetup, type SetupDraft } from "../screens/inspection_setup/InspectionSetup";
import type { StatusTab } from "../screens/system_status/StatusWidgets";
import "../styles/startup.css";
import "../styles/system-status.css";
import "../styles/working-hud.css";
import "../styles/inspection-setup.css";

type WorkScreen = "setup" | "startup" | "status" | "main" | "lighting";
export type SessionState = "LOCAL_PREVIEW" | "AUTHENTICATED" | "AUTH_REQUIRED" | "CHECKING" | "UNAVAILABLE";
const sessionPath = "/api/v1/development/session";

async function sessionRequest(path: string, init: RequestInit = {}) {
  const res = await fetch(sessionPath + path, { ...init, cache: "no-store", credentials: "same-origin" });
  const result = await res.json() as { state?: string; hardware_dispatch?: boolean; retry_after?:number };
  if (result.hardware_dispatch !== false) throw new Error("Unexpected preview response");
  return { ok: res.ok, state: result.state, retryAfter:result.retry_after };
}

function App() {
  const [session, setSession] = useState<SessionState>("CHECKING");
  const [screen, setScreen] = useState<WorkScreen>("startup");
  const [statusReturn, setStatusReturn] = useState<WorkScreen>("startup");
  const [mission, setMission] = useState<TestMission>(initialTestMission);
  const [lighting, setLighting] = useState<LightingDraft>(initialLightingDraft);
  const [statusTab, setStatusTab] = useState<StatusTab>("Overview");
  const [pinOpen, setPinOpen] = useState(false);
  const [draft,setDraft]=useState<SetupDraft>(blankSetup);
  const [identity,setIdentity]=useState<SetupDraft|null>(null);
  const entryDone=useRef(false);
  const returnScreen=useRef<WorkScreen>("setup");
  const [message, setMessage] = useState("");
  const [pending, setPending] = useState(false);
  const [logoutRequested,setLogoutRequested]=useState(false);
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
            if (result.state === "AUTH_REQUIRED") { if(entryDone.current){setDraft(blankSetup());setIdentity(null);} entryDone.current=false; setLogoutRequested(false); setScreen("startup"); setStatusTab("Overview"); setMission(initialTestMission); setLighting(initialLightingDraft); }
            else {setPinOpen(false);if(!entryDone.current){entryDone.current=true;setScreen("setup");}}
          }
        } catch {
          if (!stopped && current === generation.current && !action.current) { setSession("UNAVAILABLE"); setScreen("startup"); setPinOpen(false); setMission(initialTestMission); entryDone.current=false; }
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
    if(path==="/logout"){setLogoutRequested(true);setScreen("startup");setSession("CHECKING");setPinOpen(false);setMission(initialTestMission);setLighting(initialLightingDraft);setDraft(blankSetup());setIdentity(null);}
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 5000);
    try {
      const result = await sessionRequest(path, {
        method: "POST", signal: controller.signal,
        ...(secret === undefined ? {} : {
          headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pin: secret }),
        }),
      });
      if (result.ok && result.state === (path === "/login" ? "AUTHENTICATED" : "AUTH_REQUIRED")) {
        setSession(path === "/login" ? "AUTHENTICATED" : "AUTH_REQUIRED");
        setPinOpen(false);
        setLogoutRequested(false);
        entryDone.current=path==="/login";
        returnScreen.current="setup";
        setScreen(path==="/login"?"setup":"startup");
        setDraft(blankSetup());setIdentity(null);
        setStatusTab("Overview");
        setMission(initialTestMission);
        setLighting(initialLightingDraft);
      } else {
        setMessage(result.state === "PIN_LOCKED" ? "Too many incorrect attempts. Retry after "+Math.ceil((result.retryAfter??900)/60)+" min." :
          result.state === "RETRY_LATER" ? "Wait a moment and retry." :
          result.state === "SESSION_LIMIT" ? "Development session limit reached." :
          result.state === "AUTH_REQUIRED" ? "Incorrect PIN." : "Request not accepted.");
      }
    } catch { setMessage("Request not confirmed. Checking connection…"); if(path==="/logout")setSession("UNAVAILABLE"); }
    finally { clearTimeout(timeout); action.current = false; setPending(false); }
  }

  function openStartup() {
    // Navigation to the startup screen is not logout. Preserve only the local view context.
    if(screen!=="startup")returnScreen.current=screen;
    setMessage("");setScreen("startup");
  }

  async function resumeSession() {
    if(action.current||logoutRequested)return;
    generation.current++;
    action.current=true;setPending(true);setMessage("");
    const controller=new AbortController();
    const timeout=setTimeout(()=>controller.abort(),2500);
    try {
      const result=await sessionRequest("",{signal:controller.signal});
      if(!result.ok)throw new Error("Session unavailable");
      if(result.state==="AUTHENTICATED"||result.state==="LOCAL_PREVIEW"){
        setSession(result.state);entryDone.current=true;setPinOpen(false);
        setScreen(returnScreen.current==="startup"?"setup":returnScreen.current);
      }else if(result.state==="AUTH_REQUIRED"){
        setSession("AUTH_REQUIRED");entryDone.current=false;returnScreen.current="setup";
        setDraft(blankSetup());setIdentity(null);setMission(initialTestMission);setLighting(initialLightingDraft);
        setStatusTab("Overview");setScreen("startup");setPinOpen(true);
      }else throw new Error("Unexpected session state");
    }catch{
      setSession("UNAVAILABLE");setScreen("startup");setPinOpen(false);
      setMessage("Session unavailable. Retrying connection…");
    }finally{clearTimeout(timeout);action.current=false;setPending(false);}
  }

  function openStatus(tab: StatusTab) { setStatusReturn(screen); setStatusTab(tab); setScreen("status"); }
  const authorized = !logoutRequested && (session === "AUTHENTICATED" || session === "LOCAL_PREVIEW");
  const logout = session === "AUTHENTICATED" && !pending ? () => { void changeSession("/logout"); } : undefined;
  if (!authorized || screen==="startup") return <StartupScreen session={session} pending={pending} workAllowed={authorized} logoutRequested={logoutRequested} message={message} pinOpen={pinOpen&&session==="AUTH_REQUIRED"}
    onLogin={()=>{if(authorized){void resumeSession();}else if(session==="AUTH_REQUIRED"){setMessage("");setPinOpen(true);}}} onPin={pin=>{void changeSession("/login",pin);}} onCancelPin={()=>{setPinOpen(false);setMessage("");}}
    onLogout={logout}/>;
  return <>
    {screen === "setup" && <InspectionSetup draft={draft} onDraft={setDraft} onContinue={(confirmed,destination)=>{setIdentity(confirmed);setMission(initialTestMission);setScreen(destination);}} onStatus={openStatus} onStartup={openStartup} onLogout={logout}/>}
    {screen === "status" && <SystemStatusScreen tab={statusTab} onTab={setStatusTab} onBack={() => setScreen(statusReturn)} onLogout={logout} />}
    {screen === "main" && <MainHUD identity={identity} onSetup={()=>setScreen("setup")} mission={mission} onChange={setMission} onStatus={openStatus} onLighting={() => setScreen("lighting")} onStartup={openStartup} onLogout={logout} />}
    {screen === "lighting" && <LightingControl onSetup={()=>setScreen("setup")} draft={lighting} onDraft={setLighting} mission={mission} onMission={setMission} onBack={() => setScreen("main")} onStatus={openStatus} onStartup={openStartup} onLogout={logout} />}
    {message && <div role="status" className="session-notice">{message}</div>}
  </>;
}

const root = document.getElementById("root");
if (!root) throw new Error("Missing application root");
createRoot(root).render(<StrictMode><App /></StrictMode>);
