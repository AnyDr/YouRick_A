import { StrictMode, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { WebStateProvider } from "../store/WebStateProvider";
import { WssDataRuntimeProvider, useDataRuntime, useLiveGroup } from "../store/DataRuntimeProvider";
import {ControlNotice} from "../components/dialogs/ControlNotice";
import { RecoveryBoundary } from "../components/dialogs/ConnectionRecovery";
import { PowerProgressProvider } from "../components/dialogs/PowerProgressProvider";
import { recoveryView, workEntryAction } from "../components/dialogs/recoveryPresentation";
import { PinDialog } from "../screens/startup/PinDialog";
import { StartupScreen } from "../screens/startup/StartupScreen";
import { SystemStatusScreen } from "../screens/system_status/SystemStatusScreen";
import { toggleEventSeverity, type EventSeverity } from "../screens/system_status/livePresentation";
import { MainHUD, type ProgramView } from "../screens/main_hud/MainHUD";
import {emptyParameterDraft,validDraftParameter,type Parameter} from "../screens/main_hud/ParameterPopup";
import { LightingControl, initialLightingDraft, type LightingDraft } from "../screens/lighting_control/LightingControl";
import { DeveloperConsole,type DeveloperTab } from "../screens/developer_console/DeveloperConsole";
import { SettingsScreen } from "../screens/settings/SettingsScreen";
import { initialSettings,type SettingsTab } from "../screens/settings/SettingsDraft";
import { InspectionArchive } from "../screens/inspection_archive/InspectionArchive";
import { initialArchive } from "../screens/inspection_archive/ArchiveFixture";
import { MediaViewer } from "../screens/media_viewer/MediaViewer";
import { PROGRAM_IDS, readProgram, type ProgramMode } from "../services/programState";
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
function App() {
  const {session:sessionOwner,sessionState,revision,link,syncFailure,control}=useDataRuntime();
  const session=sessionState.state;
  const {pending,logoutRequested,message,workAllowed,role}=sessionState;
  const observer=role==="OBSERVER";
  const controlAllowed=session==="LOCAL_PREVIEW"||!!control.view?.owned&&!control.view.link_warning;
  const operatorView=role==="INSPECTOR"||role==="DEVELOPER"||session==="LOCAL_PREVIEW";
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
  const programGroup=useLiveGroup(PROGRAM_IDS,workAllowed&&!observer);
  const program=programGroup.status==="READY"?readProgram(programGroup.records[PROGRAM_IDS[0]]):null;
  const [modeRequest,setModeRequest]=useState<{mode:ProgramMode;instance:string;revision:number;status:string}|null>(null);
  const modeBusy=useRef(false);
  const requestPending=modeRequest?.status==="SENDING"||modeRequest?.status==="ADMITTED";
  // Start Offset remains a bench-only draft. Max Speed is owned by SCH.
  const [parameterDraft,setParameterDraft]=useState(emptyParameterDraft);
  const mission:ProgramView={mode:program?.mode??null,program:program?.program??null,
    ...parameterDraft,requestStatus:modeRequest?.status??null,requestPending};
  function editTestParameter(parameter:Parameter,value:number) {
    if(!workAllowed||!controlAllowed||!operatorView||!program||
       parameter!=="startOffset"||program.program!=="IDLE"||!validDraftParameter(parameter,value))return;
    setParameterDraft(prev=>({...prev,startOffset:value}));
  }
  useEffect(()=>{
    if(!modeRequest)return;
    if(!program||program.logic_instance!==modeRequest.instance||
        (program.revision>modeRequest.revision&&program.mode===modeRequest.mode)){
      setModeRequest(null);return;
    }
    const timer=window.setTimeout(()=>setModeRequest(current=>current===modeRequest?(current.status==="ADMITTED"?{...current,status:"UNCONFIRMED"}:null):current),modeRequest.status==="ADMITTED"?4000:2500);
    return ()=>window.clearTimeout(timer);
  },[modeRequest,program?.logic_instance,program?.revision,program?.mode]);
  async function setMission(next:ProgramView) {
    const view=control.view;
    if(modeBusy.current||requestPending||!program||!next.mode||next.mode===program.mode||
      program.program==="RUN"||!view?.owned||view.link_warning||!view.lease_id||!workAllowed)return;
    modeBusy.current=true;
    const pending={mode:next.mode,instance:program.logic_instance,revision:program.revision,status:"SENDING"};
    setModeRequest(pending);
    const abort=new AbortController();
    const deadline=window.setTimeout(()=>abort.abort(),2500);
    try {
      const response=await fetch("/api/v1/development/program/mode",{method:"POST",
        headers:{"Content-Type":"application/json"},credentials:"same-origin",cache:"no-store",
        signal:abort.signal,body:JSON.stringify({mode:next.mode,revision:program.revision,
          logic_instance:program.logic_instance,generation:view.generation,lease_id:view.lease_id})});
      const result=await response.json();
      const status=response.status===202&&result.state==="ADMITTED"?"ADMITTED":result.state==="UNCONFIRMED"?"UNCONFIRMED":"REJECTED";
      setModeRequest(current=>current===pending?{...pending,status}:current);
    } catch {setModeRequest(current=>current===pending?{...pending,status:"UNCONFIRMED"}:current);}
    finally {window.clearTimeout(deadline);modeBusy.current=false;}
  }
  const [audioVolume,setAudioVolume]=useState(50);
  const [lighting, setLighting] = useState<LightingDraft>(initialLightingDraft);
  const lightingReturn=useRef<"main"|"detail">("main");
  const detailZones=useRef<LightingDraft["zones"]|null>(null);
  const [detailZoom,setDetailZoom]=useState(1);
  const [setupIntent,setSetupIntent]=useState<"main"|"lighting"|undefined>();
  const [activeEvents,setActiveEvents]=useState(false);
  const [eventSeverity,setEventSeverity]=useState<EventSeverity[]>([]);
  const [eventQuery,setEventQuery]=useState("");
  const [eventSource,setEventSource]=useState("All sources");
  const [eventPeriod,setEventPeriod]=useState("All time");
  const statusPositions=useRef<Partial<Record<StatusTab,number>>>({});
  const [statusTab, setStatusTab] = useState<StatusTab>("Overview");
  const [pinOpen, setPinOpen] = useState(false);
  const [developerPinOpen,setDeveloperPinOpen]=useState(false);
  const developerCaller=useRef<WorkScreen>("main");
  const developerFromObserver=useRef(false);
  const [draft,setDraft]=useState<SetupDraft>(blankSetup);
  const [identity,setIdentity]=useState<SetupDraft|null>(null);
  const enteredRevision=useRef<number|null>(null);
  const returnScreen=useRef<WorkScreen>("setup");
  const [resumeRequested,setResumeRequested]=useState(false);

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
    statusPositions.current={};setActiveEvents(false);setEventSeverity([]);setEventQuery("");setEventSource("All sources");setEventPeriod("All time");
  }
  function enterDetail() {
    if(!controlAllowed)return;
    detailZones.current=lighting.zones;
    setDetailZoom(1);
    setScreen("detail");
  }
  function openLighting(caller:"main"|"detail") {
    if(!controlAllowed)return;
    lightingReturn.current=caller;setScreen("lighting");
  }

  function resetWorkContext() {
    enteredRevision.current=null;returnScreen.current="setup";
    setResumeRequested(false);setAudioVolume(50);resetArchive();resetSettings();resetDeveloper();
    setDraft(blankSetup());setIdentity(null);setModeRequest(null);setParameterDraft(emptyParameterDraft);setLighting(initialLightingDraft);
    resetDetail();setStatusTab("Overview");setStatusReturn("startup");resetStatusContext();
  }
  // Before paint, reset a revoked context or enter only after combined session
  // and State synchronization. Keep a working subtree on same-context loss.
  useLayoutEffect(()=>{
    const action=workEntryAction(sessionState,revision,enteredRevision.current,resumeRequested);
    if(action==="RESET"){
      setDeveloperPinOpen(false);
      if(enteredRevision.current!==null||screen!=="startup"||resumeRequested){
        const prompt=resumeRequested&&session==="AUTH_REQUIRED"&&!logoutRequested;
        resetWorkContext();setScreen("startup");setPinOpen(prompt);
      }
      return;
    }
    // A confirmed elevation rotates the session and resynchronizes State.
    // Preserve the Inspector's local draft; an Observer had no such draft.
    if(developerPinOpen&&role==="DEVELOPER"&&workAllowed){
      const caller=developerCaller.current;
      if(developerFromObserver.current){
        resetWorkContext();setStatusReturn("main");setStatusTab("Computing");
        developerOrigin.current="main";
      }else developerOrigin.current=workingOrigin(caller);
      developerReturn.current=caller==="startup"?"main":caller;
      enteredRevision.current=revision;setDeveloperPinOpen(false);setResumeRequested(false);setScreen("developer");
      return;
    }
    if(action==="ENTER"||action==="REENTER"){
      if(action==="REENTER")resetWorkContext();
      enteredRevision.current=revision;setPinOpen(false);setResumeRequested(false);setScreen(observer?"main":"setup");
    }else if(action==="RESUME"){
      setResumeRequested(false);setPinOpen(false);setScreen(observer?(returnScreen.current==="status"?"status":"main"):(returnScreen.current==="startup"?"setup":returnScreen.current));
    }
  },[session,logoutRequested,workAllowed,revision,screen,resumeRequested,pending,sessionState.confirmedAccess,role,observer,developerPinOpen]);

  function openStartup() {
    // Navigation to startup is not logout. An explicit Login rechecks access.
    if(screen!=="startup")returnScreen.current=screen;
    setResumeRequested(false);sessionOwner.clearMessage();setScreen("startup");
  }
  function resumeSession() {
    if(sessionOwner.checkNow())setResumeRequested(true);
  }
  function logoutSession(){
    if(sessionOwner.logout()){setPinOpen(false);setDeveloperPinOpen(false);}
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
    if(observer){setStatusReturn("main");setStatusTab(tab==="Network"||tab==="Vision"?tab:"Computing");setScreen("status");return;}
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
    if(!workAllowed||role===null)return;
    if(role!=="DEVELOPER"){
      developerCaller.current=screen;developerFromObserver.current=observer;
      sessionOwner.clearMessage();setDeveloperPinOpen(true);return;
    }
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
  const recovery=recoveryView(sessionState,link,syncFailure,enteredRevision.current!==null);
  const logout=sessionState.canLogout?logoutSession:undefined;
  const retry=()=>{sessionOwner.retry();};
  if (recovery.destination==="STARTUP"||screen==="startup"||(!operatorView&&!observer)) return <StartupScreen session={session} pending={pending} workAllowed={workAllowed} logoutRequested={logoutRequested} message={message} pinOpen={pinOpen&&session==="AUTH_REQUIRED"}
    recovery={recovery} onRetry={retry}
    onLogin={()=>{if(workAllowed)resumeSession();else if(session==="AUTH_REQUIRED"){sessionOwner.clearMessage();setPinOpen(true);}}}
    onObserve={()=>{sessionOwner.observe();}} onPin={pin=>{sessionOwner.login(pin);}} onCancelPin={()=>{setPinOpen(false);sessionOwner.clearMessage();}} onLogout={logout}/>;
  const developerDialog=developerPinOpen&&role!==null&&role!=="DEVELOPER"&&recovery.destination==="WORK";
  return <AudioDraftContext.Provider value={{volume:audioVolume,onVolume:setAudioVolume}}>
    <RecoveryBoundary view={recovery} onRetry={retry} onLogout={logout} inputBlocked={developerDialog}>
    {operatorView&&screen === "setup" && <InspectionSetup onDeveloper={openDeveloper} onSettings={openSettings} onArchive={openArchive} initialDestination={setupIntent} onIntentConsumed={()=>setSetupIntent(undefined)} draft={draft} onDraft={setDraft} onContinue={(confirmed,destination)=>{resetDetail();setIdentity(confirmed);setModeRequest(null);setParameterDraft(emptyParameterDraft);setScreen(destination);}} onStatus={openStatus} onStartup={openStartup} onLogout={logout}/>}
    {screen === "status" && <SystemStatusScreen onDeveloper={openDeveloper} onBack={()=>setScreen(statusReturn==="startup"?"setup":statusReturn)} onSettings={openSettings} wheelPickerRequested={wheelPickerRequested} onWheelPickerConsumed={()=>setWheelPickerRequested(false)} onArchive={openArchive} tab={statusTab} onTab={setStatusTab} activeEvents={activeEvents} onActiveEvents={setActiveEvents} severity={eventSeverity} onSeverity={label=>setEventSeverity(previous=>toggleEventSeverity(previous,label))} query={eventQuery} onQuery={setEventQuery} eventSource={eventSource} onEventSource={setEventSource} eventPeriod={eventPeriod} onEventPeriod={setEventPeriod} positions={statusPositions.current} onSetup={mission.program==="IDLE"?()=>statusNavigate("setup"):undefined} onMain={()=>statusNavigate("main")} onLighting={()=>statusNavigate("lighting")} onStartup={openStartup} onLogout={logout} />}
    {(screen === "main"||observer&&screen!=="status") && <MainHUD showReticle={settings.values.system.crosshair} onDeveloper={openDeveloper} onSettings={openSettings} onArchive={openArchive} identity={identity} onSetup={()=>{setSetupIntent(undefined);setScreen("setup");}} mission={mission} onChange={setMission} onParameter={editTestParameter} onStatus={openStatus} onLighting={()=>openLighting("main")} onInspect={enterDetail} onStartup={openStartup} onLogout={logout} />}
    {operatorView&&screen === "lighting" && <LightingControl onDeveloper={openDeveloper} onSettings={openSettings} onArchive={openArchive} onSetup={()=>leaveDetail("setup")} draft={lighting} onDraft={setLighting} mission={mission} onBack={()=>setScreen(lightingReturn.current)} onMain={()=>leaveDetail("main")} onStatus={openStatus} onStartup={openStartup} onLogout={logout} />}
    {operatorView&&screen==="archive"&&<InspectionArchive onDeveloper={openDeveloper} onSettings={openSettings} view={archiveView} onView={setArchiveView} positions={archivePositions.current} mission={mission} onMission={setMission} onBack={()=>setScreen(archiveReturn.current)} onSetup={mission.program==="IDLE"?()=>archiveNavigate("setup"):undefined} onMain={()=>archiveNavigate("main")} onLighting={()=>archiveNavigate("lighting")} onStatus={openStatus} onStartup={openStartup} onLogout={logout}/>}
    {operatorView&&screen==="settings"&&<SettingsScreen onDeveloper={openDeveloper} preview={settings} onApply={values=>setSettings(prev=>({revision:prev.revision+1,values}))} tab={settingsTab} onTab={setSettingsTab} mission={mission} onMission={setMission} onBack={()=>setScreen(settingsReturn.current)} onSetup={mission.program==="IDLE"?()=>settingsNavigate("setup"):undefined} onMain={()=>settingsNavigate("main")} onLighting={()=>settingsNavigate("lighting")} onStatus={openStatus} onWheelProfile={openWheelProfile} onArchive={openArchive} onStartup={openStartup} onLogout={logout}/>}
    {role==="DEVELOPER"&&screen==="developer"&&<DeveloperConsole tab={developerTab} onTab={setDeveloperTab} mission={mission} onMission={setMission} onBack={()=>setScreen(developerReturn.current)} onSetup={mission.program==="IDLE"?()=>developerNavigate("setup"):undefined} onMain={()=>developerNavigate("main")} onLighting={()=>developerNavigate("lighting")} onStatus={openStatus} onArchive={openArchive} onSettings={openSettings} onStartup={openStartup} onLogout={logout}/>}
    {operatorView&&screen==="detail"&&<DetailedInspection zoom={detailZoom} onZoom={setDetailZoom} onLighting={()=>openLighting("detail")} onClose={()=>leaveDetail("main")} onViewSample={()=>setScreen("viewer")}/>}
    {operatorView&&screen==="viewer"&&<MediaViewer onClose={()=>setScreen("detail")}/>}
    </RecoveryBoundary>
    {developerDialog&&<PinDialog pending={pending} message={message} title="Developer Authorization" prompt="Enter separate six-digit Developer PIN." submitLabel="Unlock"
      onSubmit={pin=>sessionOwner.elevateDeveloper(pin)} onClose={()=>{setDeveloperPinOpen(false);sessionOwner.clearMessage();}}/>}
  </AudioDraftContext.Provider>;
}

const root = document.getElementById("root");
if (!root) throw new Error("Missing application root");
createRoot(root).render(<StrictMode><WebStateProvider><WssDataRuntimeProvider><PowerProgressProvider><App /><ControlNotice/></PowerProgressProvider></WssDataRuntimeProvider></WebStateProvider></StrictMode>);
