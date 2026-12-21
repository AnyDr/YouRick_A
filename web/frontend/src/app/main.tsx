import { StrictMode, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { WebStateProvider } from "../store/WebStateProvider";
import { DataRuntimeProvider, useDataRuntime } from "../store/DataRuntimeProvider";
import { StartupScreen } from "../screens/startup/StartupScreen";
import { SystemStatusScreen } from "../screens/system_status/SystemStatusScreen";
import { MainHUD, initialTestMission, type TestMission } from "../screens/main_hud/MainHUD";
import { LightingControl, initialLightingDraft, type LightingDraft } from "../screens/lighting_control/LightingControl";
import { DeveloperConsole,type DeveloperTab } from "../screens/developer_console/DeveloperConsole";
import { SettingsScreen } from "../screens/settings/SettingsScreen";
import { initialSettings,type SettingsTab } from "../screens/settings/SettingsDraft";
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
import "../styles/settings.css";
import "../styles/developer-console.css";

type WorkScreen = "setup" | "startup" | "status" | "main" | "lighting" | "detail" | "viewer" | "archive" | "settings" | "developer";
export type SessionState = "LOCAL_PREVIEW" | "AUTHENTICATED" | "AUTH_REQUIRED" | "CHECKING" | "UNAVAILABLE";
const sessionPath = "/api/v1/development/session";

async function sessionRequest(path: string, init: RequestInit = {}) {
  const res = await fetch(sessionPath + path, { ...init, cache: "no-store", credentials: "same-origin" });
  const result = await res.json() as { state?: string; hardware_dispatch?: boolean; retry_after?:number };
  if (result.hardware_dispatch !== false) throw new Error("Unexpected preview response");
  return { ok: res.ok, state: result.state, retryAfter:result.retry_after };
}

function App() {
  const {transport} = useDataRuntime();
  const dataLogoutBlocked = useRef(false);
  function confirmDataAccess() {
    if (!dataLogoutBlocked.current && (transport.status==="STOPPED" || transport.status==="AUTH_REQUIRED")) transport.start();
  }
  const [session, setSession] = useState<SessionState>("CHECKING");
  const [screen, setScreen] = useState<WorkScreen>("startup");
  const [developerTab,setDeveloperTab]=useState<DeveloperTab>("Control");
  const developerReturn=useRef<WorkScreen>("main");
  const developerOrigin=useRef<"setup"|"main"|"lighting">("main");
  const [settings,setSettings]=useState(initialSettings);
  const [settingsTab,setSettingsTab]=useState<SettingsTab>("Operation");
  const settingsReturn=useRef<WorkScreen>("main");
  const settingsOrigin=useRef<"setup"|"main"|"lighting">("main");
  const [wheelPickerRequested,setWheelPickerRequested]=useState(false);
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
  function resetDeveloper(){setDeveloperTab("Control");developerReturn.current="main";developerOrigin.current="main";}
  function resetSettings() {setSettings(initialSettings());setSettingsTab("Operation");settingsReturn.current="main";settingsOrigin.current="main";setWheelPickerRequested(false);}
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
            if (result.state === "AUTH_REQUIRED") { transport.stop();dataLogoutBlocked.current=false;setAudioVolume(50);resetArchive();resetSettings();resetDeveloper(); if(entryDone.current){setDraft(blankSetup());setIdentity(null);} entryDone.current=false; setLogoutRequested(false); setScreen("startup"); setStatusTab("Overview"); resetStatusContext(); setMission(initialTestMission); setLighting(initialLightingDraft); resetDetail(); }
            else {confirmDataAccess();setPinOpen(false);if(!entryDone.current){entryDone.current=true;setScreen("setup");}}
          }
        } catch {
          if (!stopped && current === generation.current && !action.current) { transport.stop();setSession("UNAVAILABLE");setAudioVolume(50);resetArchive();resetSettings();resetDeveloper(); setScreen("startup"); setPinOpen(false); setMission(initialTestMission); if(detailZones.current)setLighting(initialLightingDraft); resetDetail(); entryDone.current=false; }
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
    if(path==="/logout"){dataLogoutBlocked.current=true;transport.stop();setAudioVolume(50);resetArchive();resetSettings();resetDeveloper();setLogoutRequested(true);setScreen("startup");setSession("CHECKING");setPinOpen(false);setMission(initialTestMission);setLighting(initialLightingDraft);resetDetail();resetStatusContext();setDraft(blankSetup());setIdentity(null);}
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
        setAudioVolume(50);resetArchive();resetSettings();resetDeveloper();
        if(path==="/login"){dataLogoutBlocked.current=false;confirmDataAccess();}else{transport.stop();dataLogoutBlocked.current=false;}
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
    } catch { setMessage("Request not confirmed. Checking connection…"); if(path==="/logout"){setSession("UNAVAILABLE");setAudioVolume(50);resetArchive();resetSettings();resetDeveloper();} }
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
        confirmDataAccess();setSession(result.state);entryDone.current=true;setPinOpen(false);
        setScreen(returnScreen.current==="startup"?"setup":returnScreen.current);
      }else if(result.state==="AUTH_REQUIRED"){
        transport.stop();dataLogoutBlocked.current=false;setSession("AUTH_REQUIRED");setAudioVolume(50);resetArchive();resetSettings();resetDeveloper();entryDone.current=false;returnScreen.current="setup";
        setDraft(blankSetup());setIdentity(null);setMission(initialTestMission);setLighting(initialLightingDraft);resetDetail();
        setStatusTab("Overview");resetStatusContext();setScreen("startup");setPinOpen(true);
      }else throw new Error("Unexpected session state");
    }catch{
      transport.stop();setSession("UNAVAILABLE");setAudioVolume(50);resetArchive();resetSettings();resetDeveloper();setScreen("startup");setPinOpen(false);
      setMessage("Session unavailable. Retrying connection…");
    }finally{clearTimeout(timeout);action.current=false;setPending(false);}
  }

  // Aux views retain their caller when navigating back up an existing chain.
  // Bounded traversal prevents Back cycles (e.g. Status → Settings → Status).
  function auxParent(cursor:WorkScreen):WorkScreen|null {
    return cursor==="status"?statusReturn:cursor==="archive"?archiveReturn.current:cursor==="settings"?settingsReturn.current:cursor==="developer"?developerReturn.current:null;
  }
  function auxLink(caller:WorkScreen,target:WorkScreen):WorkScreen|null {
    const seen=new Set<WorkScreen>();
    let cursor:WorkScreen=caller;
    while(!seen.has(cursor)){
      seen.add(cursor);
      const parent=auxParent(cursor);
      if(parent===null)return null;
      if(parent===target)return cursor;
      cursor=parent;
    }
    return null;
  }
  function hasAuxAncestor(caller:WorkScreen,target:WorkScreen) {return auxLink(caller,target)!==null;}
  function openStatus(tab: StatusTab) {
    // Back now returns to the immediate opener. If Status was an ancestor,
    // detach its old incoming caller link before moving it to the front.
    const child=auxLink(screen,"status");
    if(child==="archive")archiveReturn.current=statusReturn;
    else if(child==="settings")settingsReturn.current=statusReturn;
    else if(child==="developer")developerReturn.current=statusReturn;
    setWheelPickerRequested(false);setStatusReturn(screen);
    setActiveEvents(tab==="Events");setStatusTab(tab);setScreen("status");
  }
  function workingOrigin(caller:WorkScreen):"setup"|"main"|"lighting" {
    const source=caller==="status"?statusReturn:caller;
    if(source==="archive")return archiveOrigin.current;
    if(source==="settings")return settingsOrigin.current;
    if(source==="developer")return developerOrigin.current;
    return source==="setup"||source==="lighting"?source:"main";
  }
  function openDeveloper() {
    // Explicit TEST preview only; no role or lease is granted.
    if(hasAuxAncestor(screen,"developer")){setScreen("developer");return;}
    developerReturn.current=screen;developerOrigin.current=workingOrigin(screen);setScreen("developer");
  }
  function developerNavigate(destination:"main"|"lighting"|"setup") {
    if(destination==="setup"){leaveDetail("setup");return;}
    if(developerOrigin.current==="setup"){setSetupIntent(destination);setScreen("setup");return;}
    if(destination==="main"){leaveDetail("main");return;}
    if(developerOrigin.current==="lighting"){setScreen("lighting");return;}
    openLighting("main");
  }
  function openSettings() {
    // Returning through a child view must not replace the original Settings caller.
    if(hasAuxAncestor(screen,"settings")){setScreen("settings");return;}
    settingsReturn.current=screen;
    settingsOrigin.current=workingOrigin(screen);
    setScreen("settings");
  }
  function settingsNavigate(destination:"main"|"lighting"|"setup") {
    if(destination==="setup"){leaveDetail("setup");return;}
    if(settingsOrigin.current==="setup"){setSetupIntent(destination);setScreen("setup");return;}
    if(destination==="main"){leaveDetail("main");return;}
    if(settingsOrigin.current==="lighting"){setScreen("lighting");return;}
    openLighting("main");
  }
  function openWheelProfile(){openStatus("Motion");setWheelPickerRequested(true);}
  function openArchive() {
    // When returning from a diagnostics visit, preserve the original Archive caller.
    if(hasAuxAncestor(screen,"archive")){setScreen("archive");return;}
    archiveReturn.current=screen;
    archiveOrigin.current=workingOrigin(screen);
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
    if(statusReturn==="settings"){settingsNavigate(destination);return;}
    if(statusReturn==="developer"){developerNavigate(destination);return;}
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
    {screen === "setup" && <InspectionSetup onDeveloper={openDeveloper} onSettings={openSettings} onArchive={openArchive} initialDestination={setupIntent} onIntentConsumed={()=>setSetupIntent(undefined)} draft={draft} onDraft={setDraft} onContinue={(confirmed,destination)=>{resetDetail();setIdentity(confirmed);setMission(initialTestMission);setScreen(destination);}} onStatus={openStatus} onStartup={openStartup} onLogout={logout}/>}
    {screen === "status" && <SystemStatusScreen onDeveloper={openDeveloper} onBack={()=>setScreen(statusReturn==="startup"?"setup":statusReturn)} onSettings={openSettings} wheelPickerRequested={wheelPickerRequested} onWheelPickerConsumed={()=>setWheelPickerRequested(false)} onArchive={openArchive} tab={statusTab} onTab={setStatusTab} activeEvents={activeEvents} onActiveEvents={setActiveEvents} severity={eventSeverity} onSeverity={setEventSeverity} query={eventQuery} onQuery={setEventQuery} positions={statusPositions.current} onSetup={mission.program==="IDLE"?()=>statusNavigate("setup"):undefined} onMain={()=>statusNavigate("main")} onLighting={()=>statusNavigate("lighting")} onStartup={openStartup} onLogout={logout} />}
    {screen === "main" && <MainHUD onDeveloper={openDeveloper} onSettings={openSettings} onArchive={openArchive} identity={identity} onSetup={()=>{setSetupIntent(undefined);setScreen("setup");}} mission={mission} onChange={setMission} onStatus={openStatus} onLighting={()=>openLighting("main")} onInspect={enterDetail} onStartup={openStartup} onLogout={logout} />}
    {screen === "lighting" && <LightingControl onDeveloper={openDeveloper} onSettings={openSettings} onArchive={openArchive} onSetup={()=>leaveDetail("setup")} draft={lighting} onDraft={setLighting} mission={mission} onBack={()=>setScreen(lightingReturn.current)} onMain={()=>leaveDetail("main")} onStatus={openStatus} onStartup={openStartup} onLogout={logout} />}
    {screen==="archive"&&<InspectionArchive onDeveloper={openDeveloper} onSettings={openSettings} view={archiveView} onView={setArchiveView} positions={archivePositions.current} mission={mission} onMission={setMission} onBack={()=>setScreen(archiveReturn.current)} onSetup={mission.program==="IDLE"?()=>archiveNavigate("setup"):undefined} onMain={()=>archiveNavigate("main")} onLighting={()=>archiveNavigate("lighting")} onStatus={openStatus} onStartup={openStartup} onLogout={logout}/>}
    {screen==="settings"&&<SettingsScreen onDeveloper={openDeveloper} preview={settings} onApply={values=>setSettings(prev=>({revision:prev.revision+1,values}))} tab={settingsTab} onTab={setSettingsTab} mission={mission} onMission={setMission} onBack={()=>setScreen(settingsReturn.current)} onSetup={mission.program==="IDLE"?()=>settingsNavigate("setup"):undefined} onMain={()=>settingsNavigate("main")} onLighting={()=>settingsNavigate("lighting")} onStatus={openStatus} onWheelProfile={openWheelProfile} onArchive={openArchive} onStartup={openStartup} onLogout={logout}/>}
    {screen==="developer"&&<DeveloperConsole tab={developerTab} onTab={setDeveloperTab} mission={mission} onMission={setMission} onBack={()=>setScreen(developerReturn.current)} onSetup={mission.program==="IDLE"?()=>developerNavigate("setup"):undefined} onMain={()=>developerNavigate("main")} onLighting={()=>developerNavigate("lighting")} onStatus={openStatus} onArchive={openArchive} onSettings={openSettings} onStartup={openStartup} onLogout={logout}/>}
    {screen==="detail"&&<DetailedInspection zoom={detailZoom} onZoom={setDetailZoom} onLighting={()=>openLighting("detail")} onClose={()=>leaveDetail("main")} onViewSample={()=>setScreen("viewer")}/>}
    {screen==="viewer"&&<MediaViewer onClose={()=>setScreen("detail")}/>}
    {message && <div role="status" className="session-notice">{message}</div>}
  </AudioDraftContext.Provider>;
}

const root = document.getElementById("root");
if (!root) throw new Error("Missing application root");
createRoot(root).render(<StrictMode><WebStateProvider><DataRuntimeProvider><App /></DataRuntimeProvider></WebStateProvider></StrictMode>);
