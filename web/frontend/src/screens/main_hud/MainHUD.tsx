import { useState } from "react";
import { StatusTray } from "../../components/navigation/StatusTray";
import { GesturePad, HoldButton } from "../../components/controls/PreviewControls";
import type { StatusTab } from "../system_status/StatusWidgets";
import type { SetupDraft } from "../inspection_setup/InspectionSetup";
import { ParameterPopup, type Parameter } from "./ParameterPopup";
import backdrop from "../../assets/test-camera.svg";

export type TestProgram = "IDLE" | "RUN" | "PAUSE";
export type TestMode = "MAN" | "AUTO";
export type TestMission = { mode: TestMode; program: TestProgram; maxSpeed:number|null; startOffset:number|null };
export const initialTestMission: TestMission = {mode:"MAN",program:"IDLE",maxSpeed:null,startOffset:null};

export function MissionBar({ mission, onChange, blocked = false, allowPause = false, compact = false }: { mission: TestMission; onChange: (m: TestMission) => void; blocked?: boolean; allowPause?:boolean; compact?:boolean }) {
  const action = mission.program === "IDLE" ? "START" : mission.program === "RUN" ? "PAUSE" : "RESUME";
  return <div className="mission-bar">
    <div className="mode-segment">{(["MAN","AUTO"] as const).map(mode => <HoldButton key={mode} label={mode} duration={400}
      disabled={blocked||mission.program==="RUN" || mode===mission.mode} tone={mode===mission.mode?"selected":"neutral"}
      onComplete={()=>onChange({...mission,mode})}/>)}</div>
    <div className={"program-state program-"+mission.program}><small>TEST</small><strong>{compact?(mission.program==="IDLE"?"○ ":mission.program==="RUN"?"▶ ":"Ⅱ "):""}{mission.program}</strong></div>
    <HoldButton label="FINISH" duration={3000} tone="finish" disabled={blocked||mission.program==="IDLE"} onComplete={()=>onChange({...mission,program:"IDLE"})}/>
    <HoldButton label={action} duration={action==="PAUSE"?200:mission.mode==="AUTO"?800:400} tone={action==="PAUSE"?"pause":"start"} disabled={blocked&&!(allowPause&&action==="PAUSE")}
      onComplete={()=>onChange({...mission,program:mission.program==="RUN"?"PAUSE":"RUN"})}/>
  </div>;
}
type MenuProps = { onSetup?:()=>void; onClose: () => void; onMain: () => void; onLighting: () => void; onStatus: () => void; onStartup: () => void; onLogout?:()=>void };
export function WorkingMenu({ onSetup, onClose, onMain, onLighting, onStatus, onStartup, onLogout }: MenuProps) {
  return <div className="working-menu-overlay" onClick={onClose}>
    <aside className="working-menu" aria-label="Development navigation" onClick={e=>e.stopPropagation()}>
      <header><strong>YORIK-A · TEST</strong><button onClick={onClose} type="button">×</button></header>
      <button onClick={onStartup} type="button">Startup &amp; Connection</button>
      <button disabled={!onSetup} type="button" onClick={onSetup}>Inspection Setup</button>
      <button onClick={onMain} type="button">Main HUD</button>
      <button disabled type="button">Detailed Inspection</button>
      <button onClick={onLighting} type="button">Lighting Control</button>
      <button onClick={onStatus} type="button">System Status</button>
      {["Inspection Archive","Settings","Developer Console"].map(t=><button disabled type="button" key={t}>{t}</button>)}
      <div className="menu-bottom">{onLogout&&<button onClick={onLogout} type="button">Logout</button>}</div>
    </aside>
  </div>;
}
type MainProps = { identity:SetupDraft|null; onSetup?:()=>void; mission:TestMission; onChange:(m:TestMission)=>void; onStatus:(tab:StatusTab)=>void; onLighting:()=>void; onStartup:()=>void; onLogout?:()=>void };
export function MainHUD({ identity,onSetup,mission,onChange,onStatus,onLighting,onStartup,onLogout }: MainProps) {
  const [menu,setMenu]=useState(false);
  const [object,setObject]=useState(false);
  const [parameter,setParameter]=useState<Parameter|null>(null);
  const [notice,setNotice]=useState("");
  const leave=(action:()=>void)=>{setMenu(false);setObject(false);setParameter(null);action();};
  const gesturesDisabled=menu||object||parameter!==null;
  return <main className="main-hud working-screen">
    <div className="test-camera-frame"><img src={backdrop} alt="Static illustrative blade interior, not live video" draggable={false}/>
      <div className="test-reticle" aria-hidden="true"><span/><i/></div>
      <div className="camera-test-label">TEST · MECANUM LAYOUT · NO LIVE VIDEO</div>
    </div>
    <StatusTray compact onStatus={tab=>leave(()=>onStatus(tab))} onMenu={()=>{setObject(false);setParameter(null);setMenu(true);}}/>
    <div className={"main-program"+(parameter?" parameter-open":"")}><MissionBar compact mission={mission} blocked={gesturesDisabled} allowPause={parameter!==null} onChange={m=>{onChange(m);setNotice("");setParameter(null);}}/>
    </div>
    <button className="object-id" disabled={gesturesDisabled} onClick={()=>setObject(true)} type="button"><strong>{identity?((identity.farm||"—")+" · "+(identity.number||"—")):"UNREGISTERED"}</strong><span>Blade {identity?.blade??"—"} / {identity?.chamber??"CH —"}{identity?" · TEST":""}</span></button>
    <div className="inspect-anchor">
      <button className="hud-outline-action inspect-action" disabled title="Detailed Inspection is not implemented" type="button">
        <svg viewBox="0 0 32 32" aria-hidden="true"><circle cx="13" cy="13" r="10"/><path d="m20 20 9 9M8 13h10M13 8v10"/></svg><span>INSPECT</span>
      </button>
    </div>
    <div className="capture-anchor">
      <button className="hud-outline-action capture-action" disabled title="Camera service unavailable" type="button" aria-label="Panorama capture">
        <svg viewBox="0 0 32 32" aria-hidden="true"><path d="M5 8h5l2-3h8l2 3h5a3 3 0 0 1 3 3v15a3 3 0 0 1-3 3H5a3 3 0 0 1-3-3V11a3 3 0 0 1 3-3Z"/><circle cx="16" cy="18" r="7"/><path d="M24 12h2"/></svg>
      </button>
    </div>
    <div className="light-anchor">
      <button className="hud-outline-action light-action" type="button" disabled={gesturesDisabled} onClick={()=>leave(onLighting)} aria-label="Lighting control">
        <svg viewBox="0 0 32 32" aria-hidden="true"><path d="M12 23c0-4-5-5-5-11a9 9 0 0 1 18 0c0 6-5 7-5 11ZM12 26h8M14 29h4M16 1v2M3 5l3 3M29 5l-3 3M1 14h3M28 14h3"/></svg>
      </button>
    </div>
    <div className="home-group">
        <div className="ptz-readout" aria-label="Pan and tilt orientation unknown"><span>PAN —°</span><span>TILT —°</span></div>
        <HoldButton label="HOME" duration={400} disabled={gesturesDisabled} onComplete={()=>setNotice("HOME hold completed · local test only")}/>
    </div>
    <div className="motion-anchor"><GesturePad key={mission.program+mission.mode} kind="motion" disabled={gesturesDisabled||mission.mode==="AUTO"||mission.program==="PAUSE"}/></div>
    <div className="ptz-anchor"><GesturePad kind="ptz" disabled={gesturesDisabled}/></div>
    <div className="slide-anchor"><GesturePad key={mission.program+mission.mode} kind="slide" disabled={gesturesDisabled||mission.mode==="AUTO"||mission.program==="PAUSE"}/></div>
    <div className="main-readings">
      <button type="button" disabled={mission.program!=="IDLE"||gesturesDisabled} onClick={()=>setParameter("startOffset")} aria-label="Edit test start offset"><small>BLADE STATION</small><strong>— m</strong><small>Start {mission.startOffset===null?"—":mission.startOffset.toFixed(2)} m{mission.startOffset!==null?" · TEST":""}</small></button>
      <button type="button" disabled={gesturesDisabled} onClick={()=>setParameter("maxSpeed")} aria-label="Edit test max speed"><small>MAX SPEED</small><strong>{mission.maxSpeed===null?"—":mission.maxSpeed.toFixed(2)} m/s</strong><small>{mission.maxSpeed!==null?"TEST":""}</small></button>
      <div><small>ACTUAL</small><strong>— m/s</strong></div>
    </div>
    {parameter&&<ParameterPopup key={parameter} parameter={parameter} value={mission[parameter]} onClose={()=>setParameter(null)}
      onApply={value=>{if(parameter==="maxSpeed"||mission.program==="IDLE")onChange({...mission,[parameter]:value});setParameter(null);}}/>}
    {notice&&<div className="main-notice" role="status">{notice}<button type="button" onClick={()=>setNotice("")}>×</button></div>}
    {object&&<div className="object-overlay" onClick={()=>setObject(false)}><section className="dialog" onClick={e=>e.stopPropagation()}><h2>Inspection identity</h2><p>No registered mission. Test layout only.</p><dl>{[["Wind Farm",identity?.farm],["Turbine Number",identity?.number],["Turbine Name",identity?.name],["Turbine Type",identity?.turbineType],["Blade",identity?.blade],["Blade Serial",identity?.serial],["Blade Type",identity?.bladeType],["Chamber",identity?.chamber],["Inspection Date",identity?.date],["Inspector",identity?.operator]].map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value||"—"}</dd></div>)}</dl><button onClick={()=>setObject(false)} type="button">Close</button></section></div>}
    {menu&&<WorkingMenu onSetup={onSetup&&mission.program==="IDLE"?()=>leave(onSetup):undefined} onClose={()=>setMenu(false)} onMain={()=>setMenu(false)} onLighting={()=>leave(onLighting)} onStatus={()=>leave(()=>onStatus("Overview"))} onStartup={()=>leave(onStartup)} onLogout={onLogout}/>}
  </main>;
}
