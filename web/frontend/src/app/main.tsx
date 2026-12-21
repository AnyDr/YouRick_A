import { StrictMode, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { StartupScreen } from "../screens/startup/StartupScreen";
import { SystemStatusScreen } from "../screens/system_status/SystemStatusScreen";
import { MainHUD, initialTestMission, type TestMission } from "../screens/main_hud/MainHUD";
import { LightingControl, initialLightingDraft, type LightingDraft } from "../screens/lighting_control/LightingControl";
import { InspectionArchive } from "../screens/inspection_archive/InspectionArchive";
import { initialArchive } from "../screens/inspection_archive/ArchiveFixture";
import { MediaViewer } from "../screens/media_viewer/MediaViewer";
import { DetailedInspection } from "../screens/detailed_inspection/DetailedInspection";
import { InspectionSetup, blankSetup, type SetupDraft } from "../screens/inspection_setup/InspectionSetup";
import { AudioDraftContext } from "../components/navigation/StatusTray";
import type { StatusTab } from "../screens/system_status/StatusWidgets";
import "../styles/startup.css";
import "../styles/system-status.css";
import "../styles/working-hud.css";
import "../styles/inspection-setup.css";
import "../styles/detailed-inspection.css";
import "../styles/media-viewer.css";
import "../styles/inspection-archive.css";

type WorkScreen = "setup" | "startup" | "status" | "main" | "lighting" | "detail" | "viewer" | "archive";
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
  const [archiveView,setArchiveView]=useState(initialArchive);
  const archivePositions=useRef<Record<string,number>>({});
  const archiveReturn=useRef<WorkScreen>("main");
  const archiveOrigin=useRef<"setup"|"main"|"lighting">("main");
  const [statusReturn, setStatusReturn] = useState<WorkScreen>("startup");
  const [mission, setMission] = useState<TestMission>(initialTestMission);
  const [audioVolume,setAudioVolume]=useState(50);
  const [lighting, setLighting] = useState<LightingDraft>(initialLightingDraft);
  const lightingReturn=useRef<"main"|"detail">("main");
  const detailZones=useRef<LightingDraft["zones"]|null>(null);
  const [detailZoom,setDetailZoom]=useState(1);
  const [setupIntent,setSetupIntent]=useState<"main"|"lighting"|undefined>();
  const [activeEvents,setActiveEvents]=useState(false);
  const [eventSeverity,setEventSeverity]=useState("All");
  const [eventQuery,setEventQuery]=useState("");
  const statusPositions=useRef<Partial<Record<StatusTab,number>>>({});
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

  function leaveDetail(destination: "main"|"setup") {
    const original=detailZones.current;
    detailZones.current=null;
    lightingReturn.current="main";
    setDetailZoom(1);
    if(original)setLighting(prev=>({...prev,zones:original}));
    setSetupIntent(undefined);setScreen(destination);
  }
  function resetDetail() {
    detailZones.current=null;lightingReturn.current="main";setDetailZoom(1);setSetupIntent(undefined);
  }
  function resetArchive() { setArchiveView(initialArchive());archivePositions.current={};archiveReturn.current="main";archiveOrigin.current="main"; }
  function resetStatusContext() {
    statusPositions.current={};setActiveEvents(false);setEventSeverity("All");setEventQuery("");
  }
  function enterDetail() {
    detailZones.current=lighting.zones;
    setDetailZoom(1);
    setMission(prev=>prev.program==="RUN"?{...prev,program:"PAUSE"}:prev);
    setScreen("detail");
  }
  function openLighting(caller:"main"|"detail") {
    lightingReturn.current=caller;setScreen("lighting");
  }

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
            if (result.state === "AUTH_REQUIRED") { setAudioVolume(50);resetArchive(); if(entryDone.current){setDraft(blankSetup());setIdentity(null);} entryDone.current=false; setLogoutRequested(false); setScreen("startup"); setStatusTab("Overview"); resetStatusContext(); setMission(initialTestMission); setLighting(initialLightingDraft); resetDetail(); }
            else {setPinOpen(false);if(!entryDone.current){entryDone.current=true;setScreen("setup");}}
          }
        } catch {
          if (!stopped && current === generation.current && !action.current) { setSession("UNAVAILABLE");setAudioVolume(50);resetArchive(); setScreen("startup"); setPinOpen(false); setMission(initialTestMission); if(detailZones.current)setLighting(initialLightingDraft); resetDetail(); entryDone.current=false; }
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
    if(path==="/logout"){setAudioVolume(50);resetArchive();setLogoutRequested(true);setScreen("startup");setSession("CHECKING");setPinOpen(false);setMission(initialTestMission);setLighting(initialLightingDraft);resetDetail();resetStatusContext();setDraft(blankSetup());setIdentity(null);}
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
        setAudioVolume(50);resetArchive();
        setSession(path === "/login" ? "AUTHENTICATED" : "AUTH_REQUIRED");
        setPinOpen(false);
        setLogoutRequested(false);
        entryDone.current=path==="/login";
        returnScreen.current="setup";
        setScreen(path==="/login"?"setup":"startup");
        setDraft(blankSetup());setIdentity(null);
        setStatusTab("Overview");resetStatusContext();
        setMission(initialTestMission);
        setLighting(initialLightingDraft);resetDetail();
      } else {
        setMessage(result.state === "PIN_LOCKED" ? "Too many incorrect attempts. Retry after "+Math.ceil((result.retryAfter??900)/60)+" min." :
          result.state === "RETRY_LATER" ? "Wait a moment and retry." :
          result.state === "SESSION_LIMIT" ? "Development session limit reached." :
          result.state === "AUTH_REQUIRED" ? "Incorrect PIN." : "Request not accepted.");
      }
    } catch { setMessage("Request not confirmed. Checking connection…"); if(path==="/logout"){setSession("UNAVAILABLE");setAudioVolume(50);resetArchive();} }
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
        setSession("AUTH_REQUIRED");setAudioVolume(50);resetArchive();entryDone.current=false;returnScreen.current="setup";
        setDraft(blankSetup());setIdentity(null);setMission(initialTestMission);setLighting(initialLightingDraft);resetDetail();
        setStatusTab("Overview");resetStatusContext();setScreen("startup");setPinOpen(true);
      }else throw new Error("Unexpected session state");
    }catch{
      setSession("UNAVAILABLE");setAudioVolume(50);resetArchive();setScreen("startup");setPinOpen(false);
      setMessage("Session unavailable. Retrying connection…");
    }finally{clearTimeout(timeout);action.current=false;setPending(false);}
  }

  function openStatus(tab: StatusTab) { setStatusReturn(screen); setActiveEvents(tab==="Events");setStatusTab(tab); setScreen("status"); }
  function openArchive() {
    // When returning from a diagnostics visit, preserve the original Archive caller.
    if(screen==="status"&&statusReturn==="archive"){setScreen("archive");return;}
    archiveReturn.current=screen;
    const origin=screen==="status"?statusReturn:screen;
    archiveOrigin.current=origin==="setup"||origin==="lighting"?origin:"main";
    setScreen("archive");
  }
  function archiveNavigate(destination:"main"|"lighting"|"setup") {
    if(destination==="setup"){setSetupIntent(undefined);leaveDetail("setup");return;}
    if(archiveOrigin.current==="setup"){setSetupIntent(destination);setScreen("setup");return;}
    if(destination==="main"){leaveDetail("main");return;}
    if(archiveOrigin.current==="lighting"){setScreen("lighting");return;}
    openLighting("main");
  }
  function statusNavigate(destination:"main"|"lighting"|"setup") {
    if(destination==="setup"){setSetupIntent(undefined);leaveDetail("setup");return;}
    if(statusReturn==="archive"){archiveNavigate(destination);return;}
    // A diagnostic visit from Setup must not bypass its omission confirmation.
    if(statusReturn==="setup"){setSetupIntent(destination);setScreen("setup");return;}
    if(destination==="main"){leaveDetail("main");return;}
    if(statusReturn==="lighting"){setScreen("lighting");return;}
    openLighting("main");
  }
  const authorized = !logoutRequested && (session === "AUTHENTICATED" || session === "LOCAL_PREVIEW");
  const logout = session === "AUTHENTICATED" && !pending ? () => { void changeSession("/logout"); } : undefined;
  if (!authorized || screen==="startup") return <StartupScreen session={session} pending={pending} workAllowed={authorized} logoutRequested={logoutRequested} message={message} pinOpen={pinOpen&&session==="AUTH_REQUIRED"}
    onLogin={()=>{if(authorized){void resumeSession();}else if(session==="AUTH_REQUIRED"){setMessage("");setPinOpen(true);}}} onPin={pin=>{void changeSession("/login",pin);}} onCancelPin={()=>{setPinOpen(false);setMessage("");}}
    onLogout={logout}/>;
  return <AudioDraftContext.Provider value={{volume:audioVolume,onVolume:setAudioVolume}}>
    {screen === "setup" && <InspectionSetup onArchive={openArchive} initialDestination={setupIntent} onIntentConsumed={()=>setSetupIntent(undefined)} draft={draft} onDraft={setDraft} onContinue={(confirmed,destination)=>{resetDetail();setIdentity(confirmed);setMission(initialTestMission);setScreen(destination);}} onStatus={openStatus} onStartup={openStartup} onLogout={logout}/>}
    {screen === "status" && <SystemStatusScreen onArchive={openArchive} tab={statusTab} onTab={setStatusTab} activeEvents={activeEvents} onActiveEvents={setActiveEvents} severity={eventSeverity} onSeverity={setEventSeverity} query={eventQuery} onQuery={setEventQuery} positions={statusPositions.current} onSetup={mission.program==="IDLE"?()=>statusNavigate("setup"):undefined} onMain={()=>statusNavigate("main")} onLighting={()=>statusNavigate("lighting")} onStartup={openStartup} onLogout={logout} />}
    {screen === "main" && <MainHUD onArchive={openArchive} identity={identity} onSetup={()=>{setSetupIntent(undefined);setScreen("setup");}} mission={mission} onChange={setMission} onStatus={openStatus} onLighting={()=>openLighting("main")} onInspect={enterDetail} onStartup={openStartup} onLogout={logout} />}
    {screen === "lighting" && <LightingControl onArchive={openArchive} onSetup={()=>leaveDetail("setup")} draft={lighting} onDraft={setLighting} mission={mission} onBack={()=>setScreen(lightingReturn.current)} onMain={()=>leaveDetail("main")} onStatus={openStatus} onStartup={openStartup} onLogout={logout} />}
    {screen==="archive"&&<InspectionArchive view={archiveView} onView={setArchiveView} positions={archivePositions.current} mission={mission} onMission={setMission} onBack={()=>setScreen(archiveReturn.current)} onSetup={mission.program==="IDLE"?()=>archiveNavigate("setup"):undefined} onMain={()=>archiveNavigate("main")} onLighting={()=>archiveNavigate("lighting")} onStatus={openStatus} onStartup={openStartup} onLogout={logout}/>}
    {screen==="detail"&&<DetailedInspection zoom={detailZoom} onZoom={setDetailZoom} onLighting={()=>openLighting("detail")} onClose={()=>leaveDetail("main")} onViewSample={()=>setScreen("viewer")}/>}
    {screen==="viewer"&&<MediaViewer onClose={()=>setScreen("detail")}/>}
    {message && <div role="status" className="session-notice">{message}</div>}
  </AudioDraftContext.Provider>;
}

const root = document.getElementById("root");
if (!root) throw new Error("Missing application root");
createRoot(root).render(<StrictMode><App /></StrictMode>);
