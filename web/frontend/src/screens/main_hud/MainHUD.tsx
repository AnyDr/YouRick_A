import { useContext, useLayoutEffect, useState } from "react";
import { PowerDialog } from "../../components/dialogs/PowerDialog";
import { usePowerProgress } from "../../components/dialogs/PowerProgressProvider";
import { useDataRuntime, useLiveGroup } from "../../store/DataRuntimeProvider";
import { MOTION_VELOCITY_IDS, mainSpeedPresentation } from "../system_status/livePresentation";
import { StatusTray } from "../../components/navigation/StatusTray";
import { useTestNumber } from "../../components/indicators/TestReadout";
import { formatTestNumber } from "../../components/indicators/testPresentation";
import { GesturePad, HoldButton } from "../../components/controls/PreviewControls";
import { WorkInputBlocked } from "../../components/controls/WorkInputContext";
import type { StatusTab } from "../system_status/StatusWidgets";
import type { SetupDraft } from "../inspection_setup/InspectionSetup";
import { ParameterPopup, type Parameter } from "./ParameterPopup";
import {formatMotionSpeed,motionSpeedPending} from "../../services/controlChannel";
import backdrop from "../../assets/test-camera.svg";

export function PhotoIcon(){return <svg viewBox="0 0 32 32" aria-hidden="true"><path d="M5 8h5l2-3h8l2 3h5a3 3 0 0 1 3 3v15a3 3 0 0 1-3 3H5a3 3 0 0 1-3-3V11a3 3 0 0 1 3-3Z"/><circle cx="16" cy="18" r="7"/><path d="M24 12h2"/></svg>;}

export type ProgramView = {
  mode: "MAN"|"AUTO"|null; program:"IDLE"|"RUN"|"PAUSE"|null;
  startOffset:number|null; requestStatus:string|null; requestPending:boolean;
};

export function MissionBar({mission,onChange,blocked=false,compact=false,onModeDialog}:{
  mission:ProgramView;onChange:(m:ProgramView)=>void;blocked?:boolean;allowPause?:boolean;compact?:boolean;onModeDialog?:(open:boolean)=>void
}) {
  const recoveryBlocked=useContext(WorkInputBlocked);
  const [modeOpen,setModeOpen]=useState(false);
  const modeBlocked=blocked||recoveryBlocked||!mission.program||!mission.mode||mission.program==="RUN"||mission.requestPending;
  function showMode(open:boolean){setModeOpen(open);onModeDialog?.(open);}
  useLayoutEffect(()=>{if(modeBlocked)showMode(false);},[modeBlocked]);
  useLayoutEffect(()=>()=>onModeDialog?.(false),[onModeDialog]);
  const action = mission.program==="RUN"?"PAUSE":mission.program==="PAUSE"?"RESUME":"START";
  const activeMission=mission.program==="RUN"||mission.program==="PAUSE";
  return <div className={"mission-bar"+(activeMission?" mission-active":"")}>
    <div className="mode-segment"><HoldButton label={mission.mode??"MODE —"} hint="Hold to select mode" duration={400}
      disabled={modeBlocked} tone="selected" onComplete={()=>showMode(true)}><span className="mode-trigger-content">{mission.mode??"MODE —"}<svg className="mode-chevron" viewBox="0 0 24 24" aria-hidden="true"><path d="m5 9 7 7 7-7"/></svg></span></HoldButton>
      {modeOpen&&!modeBlocked&&<><div className="mode-dismiss" onClick={()=>showMode(false)} aria-hidden="true"/>
        <section className="mode-options dialog" role="dialog" aria-modal="true" aria-label="Select operating mode" onKeyDown={e=>{if(e.key==="Escape")showMode(false);}}>
          <header><h2>Mode</h2><button type="button" aria-label="Close mode selection" onClick={()=>showMode(false)}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18"/></svg></button></header>
          {(["MAN","AUTO"] as const).map(mode=><button type="button" key={mode} aria-pressed={mission.mode===mode} disabled={modeBlocked} onClick={()=>{showMode(false);if(mode!==mission.mode&&!modeBlocked)onChange({...mission,mode});}}><span>{mode}</span>{mission.mode===mode&&<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12 4 4L19 6"/></svg>}</button>)}
        </section></>}
    </div>
    {activeMission&&<HoldButton label="FINISH" duration={3000} tone="finish" disabled onComplete={()=>{}}/>}
    <HoldButton label={action} duration={400} tone={action==="PAUSE"?"pause":"start"} disabled onComplete={()=>{}}/>
    <div className={"program-state program-"+(mission.program??"UNKNOWN")}>
      {compact&&<small>{mission.requestStatus??(mission.program?"LIVE":"UNAVAILABLE")}</small>}
      <strong>{compact&&mission.program?(mission.program==="IDLE"?"○ ":mission.program==="RUN"?"▶ ":"Ⅱ "):""}{mission.program??"UNKNOWN"}</strong>
      {!compact&&(mission.requestStatus||!mission.program)&&<small>{mission.requestStatus??"UNAVAILABLE"}</small>}
    </div>
  </div>;
}
type MenuPage = "startup" | "setup" | "main" | "lighting" | "status" | "archive" | "settings" | "developer" | "logout";
type MenuProps = { current:"setup"|"main"|"lighting"|"status"|"archive"|"settings"|"developer"; onDeveloper?:()=>void; onSettings?:()=>void; onArchive?:()=>void; onSetup?:()=>void; onClose: () => void; onMain: () => void; onLighting: () => void; onStatus: () => void; onStartup: () => void; onLogout?:()=>void };
const menuIcons:Record<MenuPage,string> = {
  startup:"M12 3v9M6 5a9 9 0 1 0 12 0",
  setup:"M8 5H5v16h14V5h-3M8 3h8v4H8zM8 11h8M8 15h8M8 18h5",
  main:"M3 4h18v16H3zM8 12h8M12 8v8",
  lighting:"M9 18h6M10 21h4M8 15a6 6 0 1 1 8 0l-1 2H9zM12 1v1M3 5l2 2M21 5l-2 2",
  status:"M3 12h4l3-7 4 14 3-7h4",
  archive:"M3 7h18v14H3zM2 3h20v4H2zM9 11h6",
  settings:"M4 6h16M4 12h16M4 18h16M8 3v6M16 9v6M10 15v6",
  developer:"M8 5l-5 7 5 7M16 5l5 7-5 7M14 4l-4 16",
  logout:"M10 4H4v16h6M9 12h12m-5-5 5 5-5 5"
};
function MenuIcon({page}:{page:MenuPage}) {
  return <svg viewBox="0 0 24 24" aria-hidden="true"><path d={menuIcons[page]}/></svg>;
}
export function WorkingMenu({ current,onSetup,onArchive,onSettings,onDeveloper, onClose, onMain, onLighting, onStatus, onStartup, onLogout }: MenuProps) {
  const [powerOpen,setPowerOpen]=useState(false);
  const {sessionState,control}=useDataRuntime();
  const role=sessionState.role;
  const eligible=role==="INSPECTOR"||role==="DEVELOPER";
  const view=control.view;
  const powerProgress=usePowerProgress();
  const entries:{page:MenuPage;label:string;action?:()=>void}[]=[
    {page:"startup",label:"Startup & Connection",action:onStartup},
    {page:"setup",label:"Inspection Setup",action:onSetup},
    {page:"main",label:"Main HUD",action:onMain},
    {page:"lighting",label:"Lighting Control",action:onLighting},
    {page:"status",label:"System Status",action:onStatus},
    {page:"archive",label:"Inspection Archive",action:onArchive},
    {page:"settings",label:"Settings",action:onSettings},
    {page:"developer",label:"Developer Console",action:role!==null?onDeveloper:undefined}
  ];
  return <div className="working-menu-overlay" onClick={onClose}>
    <aside className="working-menu" aria-label="Navigation" onClick={e=>e.stopPropagation()}>
      <header><div className="menu-brand"><strong>YORIK-A</strong><small>{role??"TEST"}</small></div>
        <button className="menu-close" onClick={onClose} type="button" aria-label="Close menu"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 5l7 7-7 7M12 5l7 7-7 7"/></svg></button></header>

      <nav className="menu-links" aria-label="Screens">
        {entries.filter(({page})=>role==="OBSERVER"?["startup","main","status","developer"].includes(page):page!=="developer"||role!==null).map(({page,label,action})=><button key={page} className="menu-link" type="button" disabled={!action||(page==="lighting"&&eligible&&!view?.owned)} aria-current={page===current?"page":undefined} onClick={action}><MenuIcon page={page}/><span>{label}</span>{page===current&&<span className="menu-current-dot" aria-hidden="true"/>}{page==="developer"&&role!=="DEVELOPER"&&<span className="menu-lock" title="Developer authorization locked"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/></svg></span>}</button>)}
      </nav>
      <div className="menu-bottom">{onLogout&&<button className="menu-link menu-logout" onClick={onLogout} type="button"><MenuIcon page="logout"/><span>Logout</span></button>}{eligible&&(powerProgress.available||powerProgress.tracking)&&<button className="menu-link menu-power" type="button" aria-label="Power control" onClick={()=>{if(powerProgress.tracking){powerProgress.show();onClose();}else setPowerOpen(true);}}><MenuIcon page="startup"/></button>}</div>
    </aside>
    {powerOpen&&eligible&&powerProgress.available&&<PowerDialog key={view?.generation} onClose={()=>setPowerOpen(false)} onSubmitted={onClose}/>}
  </div>;
}
// HUD-02 reserves its only video surface for CAM05. The static TEST artwork
// must never be treated as a live course stream when the device is absent.
function CoursePlaceholder({reticle=true}:{reticle?:boolean}) {
  return <div className="test-camera-frame"><img src={backdrop} alt="Static illustrative blade interior, not live video" draggable={false}/>
    {reticle&&<svg className="test-reticle" viewBox="0 0 100 100" aria-hidden="true"><path d="M27 88 47 49M73 88 53 49M40 23 47 43M60 23 53 43"/></svg>}
    <div className="camera-test-label">CAM05 · TEST IMAGE · NO LIVE VIDEO</div>
  </div>;
}
type MainProps = { onDeveloper:()=>void; onSettings:()=>void; onArchive:()=>void; identity:SetupDraft|null; showReticle:boolean; onSetup?:()=>void; mission:ProgramView; onChange:(m:ProgramView)=>void; onParameter:(parameter:Parameter,value:number)=>void; onStatus:(tab:StatusTab)=>void; onLighting:()=>void; onInspect:()=>void; onStartup:()=>void; onLogout?:()=>void };
export function MainHUD({ identity,showReticle,onSetup,onArchive,onSettings,onDeveloper,mission,onChange,onParameter,onStatus,onLighting,onInspect,onStartup,onLogout }: MainProps) {
  const [menu,setMenu]=useState(false);
  const {sessionState,control,link,motionInput,selectMotionSpeed}=useDataRuntime();
  const [audioOpen,setAudioOpen]=useState(false);
  const [object,setObject]=useState(false);
  const [parameter,setParameter]=useState<Parameter|null>(null);
  const [notice,setNotice]=useState("");
  const [modeOpen,setModeOpen]=useState(false);
  const recoveryBlocked=useContext(WorkInputBlocked);
  const leave=(action:()=>void)=>{setMenu(false);setObject(false);setParameter(null);action();};
  const generation=control.view?.generation;
  const authorityAllowed=sessionState.state==="LOCAL_PREVIEW"||!!control.view?.owned&&!control.view.link_warning;
  useLayoutEffect(()=>{setParameter(null);setObject(false);},[generation,authorityAllowed,sessionState.workAllowed,recoveryBlocked]);
  const parameterAllowed=authorityAllowed&&sessionState.workAllowed&&!recoveryBlocked&&!!mission.program;
  const speedProfile=control.view?.motion_speed;
  const speedResult=control.motionSpeedResult;
  const speedPending=motionSpeedPending(speedResult);
  const speedAllowed=parameterAllowed&&mission.program==="IDLE"&&!!speedProfile&&
    !!control.view?.owned&&!control.view.protection_active&&!speedPending;
  useLayoutEffect(()=>{if(mission.program!=="IDLE")setParameter(null);},[mission.program]);
  // Any changed or retired catalogue closes the editor rather than applying a
  // stale selection under another revision.
  useLayoutEffect(()=>{setParameter(p=>p==="maxSpeed"?null:p);},[speedProfile?.revision]);
  const barBlocked=menu||object||parameter!==null||audioOpen||!authorityAllowed||speedPending;
  const gesturesDisabled=barBlocked||modeOpen;
  const testMAN=!!control.motionTest&&mission.mode==="MAN";
  const liveIdle=link.status==="CONNECTED"&&!!speedProfile?.selected_percent&&!!control.view?.owned&&!control.view.protection_active;
  const motionAllowed=(testMAN||liveIdle)&&mission.program==="IDLE"&&
    sessionState.workAllowed&&!mission.requestPending&&!gesturesDisabled&&!recoveryBlocked;
  const previewPad=sessionState.state==="LOCAL_PREVIEW"&&mission.mode==="MAN"&&mission.program==="IDLE"&&!gesturesDisabled;
  useLayoutEffect(()=>{if(!motionAllowed)motionInput("motion","cancel");return ()=>motionInput("motion","cancel");},[motionAllowed,generation,speedProfile?.revision]);
  const station=useTestNumber("motion.blade_station");
  const motion=useLiveGroup(MOTION_VELOCITY_IDS,sessionState.workAllowed&&(sessionState.role==="INSPECTOR"||sessionState.role==="DEVELOPER"));
  const speed=mainSpeedPresentation(motion.status==="READY"&&link.status==="CONNECTED"?motion.records[MOTION_VELOCITY_IDS[0]]:null);
  const pan=useTestNumber("peripherals.ptz.pan.measured"),tilt=useTestNumber("peripherals.ptz.tilt.measured");
  if(sessionState.role==="OBSERVER")return <main className="main-hud working-screen">
    <CoursePlaceholder reticle={false}/>
    <StatusTray onStatus={onStatus} onMenu={()=>setMenu(true)}/>
    {menu&&<WorkingMenu current="main" onDeveloper={()=>leave(onDeveloper)} onClose={()=>setMenu(false)} onMain={()=>setMenu(false)} onLighting={()=>{}} onStatus={()=>leave(()=>onStatus("Computing"))} onStartup={()=>leave(onStartup)} onLogout={onLogout}/>}
  </main>;
  return <main className="main-hud working-screen">
    <CoursePlaceholder reticle={showReticle}/>
    <StatusTray onAudioOpenChange={open=>{setAudioOpen(open);if(open){setObject(false);setParameter(null);setMenu(false);}}} onStatus={tab=>leave(()=>onStatus(tab))} onMenu={()=>{setObject(false);setParameter(null);setMenu(true);}}/>
    <div className={"main-program"+(parameter||audioOpen?" parameter-open":"")+(audioOpen?" audio-open":"")+(modeOpen?" mode-open":"")}><MissionBar key={generation} mission={mission} blocked={barBlocked} onModeDialog={setModeOpen} allowPause={parameter!==null||audioOpen} onChange={m=>{onChange(m);setNotice("");setParameter(null);}}/>
    </div>
    <button className="object-id" disabled={gesturesDisabled} onClick={()=>setObject(true)} type="button"><strong>{identity?((identity.farm||"—")+" · "+(identity.number||"—")):"UNREGISTERED"}</strong><span>Blade {identity?.blade??"—"} / {identity?.chamber??"CH —"}{identity?" · TEST":""}</span></button>
    <div className="inspect-anchor">
      <HoldButton key={generation} label="INSPECT" duration={400} className="hud-outline-action inspect-action" disabled={gesturesDisabled} onComplete={()=>leave(onInspect)}>
        <svg viewBox="0 0 32 32" aria-hidden="true"><circle cx="13" cy="13" r="10"/><path d="m20 20 9 9M8 13h10M13 8v10"/></svg><span>INSPECT</span>
      </HoldButton>
    </div>
    <div className="capture-anchor">
      <button className="hud-outline-action capture-action" disabled title="Camera service unavailable" type="button" aria-label="Panorama capture">
        <PhotoIcon/>
      </button>
    </div>
    <div className="light-anchor">
      <button className="hud-outline-action light-action" type="button" disabled={gesturesDisabled} onClick={()=>leave(onLighting)} aria-label="Lighting control">
        <svg viewBox="0 0 32 32" aria-hidden="true"><path d="M12 23c0-4-5-5-5-11a9 9 0 0 1 18 0c0 6-5 7-5 11ZM12 26h8M14 29h4M16 1v2M3 5l3 3M29 5l-3 3M1 14h3M28 14h3"/></svg>
      </button>
    </div>
    <div className="home-group">
        {(pan!==null||tilt!==null)&&<small className="ptz-test-label">TEST</small>}
        <div className="ptz-readout" aria-label={pan===null&&tilt===null?"Pan and tilt orientation unknown":"TEST pan and tilt orientation"}><span>PAN {pan===null?"—°":formatTestNumber("peripherals.ptz.pan.measured",pan)}</span><span>TILT {tilt===null?"—°":formatTestNumber("peripherals.ptz.tilt.measured",tilt)}</span></div>
        <HoldButton key={generation} label="HOME" duration={400} disabled={gesturesDisabled} onComplete={()=>setNotice("HOME hold completed · local test only")}/>
    </div>
    <div className="motion-anchor"><GesturePad key={(generation??"")+mission.program+mission.mode} kind="motion" onInput={motionAllowed?(phase,x,y)=>motionInput("motion",phase,x,y):undefined} disabled={!motionAllowed&&!previewPad}/></div>
    <div className="ptz-anchor"><GesturePad key={generation} kind="ptz" disabled={gesturesDisabled}/></div>
    <div className="slide-anchor"><GesturePad key={(generation??"")+mission.program+mission.mode} kind="slide" onInput={motionAllowed?(phase,x,y)=>motionInput("slide",phase,x,y):undefined} disabled={!motionAllowed&&!previewPad}/></div>
    <div className="main-readings">
      <button type="button" disabled={!parameterAllowed||mission.program!=="IDLE"||gesturesDisabled} onClick={()=>setParameter("startOffset")} aria-label="Edit test start offset"><small>BLADE STATION{station!==null?" · TEST":""}</small><strong>{station===null?"— m":formatTestNumber("motion.blade_station",station)}</strong><small>Start {mission.startOffset===null?"—":mission.startOffset.toFixed(2)} m · TEST</small></button>
      <button type="button" disabled={!speedAllowed||gesturesDisabled} onClick={()=>setParameter("maxSpeed")} aria-label="Edit max speed"><small>MAX SPEED</small><strong>{speedProfile?.selected_percent?formatMotionSpeed(speedProfile.selected_percent):"—"}</strong><small className="parameter-draft-status" title={speedResult?.code}>{!speedProfile?"Unavailable":speedPending?"Pending":speedResult?.phase==="UNCONFIRMED"?"Unconfirmed":speedResult?.phase==="REJECTED"?"Rejected":speedProfile.selected_percent?"Selected":"Not selected"}</small></button>
      <div className="actual-speed"><small>ACTUAL X</small><strong>{speed.value}</strong><small className="actual-speed-status">{speed.status||" "}</small></div>
    </div>
    {parameter&&parameterAllowed&&mission.program==="IDLE"&&(parameter==="startOffset"||speedAllowed)&&
      <ParameterPopup key={parameter} parameter={parameter} value={parameter==="startOffset"?mission.startOffset:null}
        speedProfile={parameter==="maxSpeed"?speedProfile:undefined} onClose={()=>setParameter(null)}
        onApply={value=>{
          if(parameter==="maxSpeed"&&speedAllowed&&speedProfile){
            if(!selectMotionSpeed(value,speedProfile.revision))setNotice("Max Speed request not sent");
          }else if(parameter==="startOffset"&&parameterAllowed&&mission.program==="IDLE")onParameter(parameter,value);
          setParameter(null);
        }}/>}
    {notice&&<div className="main-notice" role="status">{notice}<button type="button" onClick={()=>setNotice("")}>×</button></div>}
    {object&&<div className="object-overlay" onClick={()=>setObject(false)}><section className="dialog inspection-identity-dialog" role="dialog" aria-modal="true" aria-label="Inspection identity" onClick={e=>e.stopPropagation()}><header><h2>Inspection identity</h2><button type="button" aria-label="Close inspection identity" onClick={()=>setObject(false)}>×</button></header><p>No registered mission</p><dl>{[["Wind Farm",identity?.farm],["Turbine Number",identity?.number],["Turbine Name",identity?.name],["Turbine Type",identity?.turbineType],["Blade",identity?.blade],["Blade Serial",identity?.serial],["Blade Type",identity?.bladeType],["Chamber",identity?.chamber],["Inspection Date",identity?.date],["Inspector",identity?.operator]].map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value||"—"}</dd></div>)}</dl></section></div>}
    {menu&&<WorkingMenu current="main" onDeveloper={()=>leave(onDeveloper)} onSettings={()=>leave(onSettings)} onArchive={()=>leave(onArchive)} onSetup={onSetup&&mission.program==="IDLE"?()=>leave(onSetup):undefined} onClose={()=>setMenu(false)} onMain={()=>setMenu(false)} onLighting={()=>leave(onLighting)} onStatus={()=>leave(()=>onStatus("Overview"))} onStartup={()=>leave(onStartup)} onLogout={onLogout}/>}
  </main>;
}
