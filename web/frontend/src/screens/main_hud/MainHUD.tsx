import { useState } from "react";
import { StatusTray } from "../../components/navigation/StatusTray";
import { GesturePad, HoldButton } from "../../components/controls/PreviewControls";
import type { StatusTab } from "../system_status/StatusWidgets";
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
type MenuProps = { onClose: () => void; onMain: () => void; onLighting: () => void; onStatus: () => void; onStartup: () => void; onLogout?:()=>void };
export function WorkingMenu({ onClose, onMain, onLighting, onStatus, onStartup, onLogout }: MenuProps) {
  return <div className="working-menu-overlay" onClick={onClose}>
    <aside className="working-menu" aria-label="Development navigation" onClick={e=>e.stopPropagation()}>
      <header><strong>YORIK-A · TEST</strong><button onClick={onClose} type="button">×</button></header>
      <button onClick={onMain} type="button">Main HUD</button>
      <button onClick={onLighting} type="button">Lighting Control</button>
      <button onClick={onStatus} type="button">System Status</button>
      {["Inspection Setup","Detailed Inspection","Inspection Archive","Settings","Developer Console"].map(t=><button disabled type="button" key={t}>{t}</button>)}
      <div className="menu-bottom"><button onClick={onStartup} type="button">Startup</button>{onLogout&&<button onClick={onLogout} type="button">Logout</button>}</div>
    </aside>
  </div>;
}
type MainProps = { mission:TestMission; onChange:(m:TestMission)=>void; onStatus:(tab:StatusTab)=>void; onLighting:()=>void; onStartup:()=>void; onLogout?:()=>void };
export function MainHUD({ mission,onChange,onStatus,onLighting,onStartup,onLogout }: MainProps) {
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
      <button className="object-id" disabled={parameter!==null} onClick={()=>setObject(v=>!v)} type="button"><strong>UNREGISTERED</strong><span>Blade — / CH —</span></button>
    </div>
    <div className="main-actions">
      <div><button disabled title="Camera service unavailable" type="button" aria-label="Panorama capture"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5"><path d="M3 7h5l2-3h4l2 3h5v13H3z"/><circle cx="12" cy="13" r="4"/></svg></button>
      <button type="button" onClick={()=>leave(onLighting)} aria-label="Lighting control"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5"><path d="M9 17c0-3-4-4-4-9a7 7 0 0 1 14 0c0 5-4 6-4 9zM9 20h6m-5 3h4"/></svg></button></div>
      <button disabled title="Detailed Inspection is not implemented" type="button">⌕ INSPECT</button>
      <HoldButton label="HOME" duration={400} disabled={gesturesDisabled} onComplete={()=>setNotice("HOME hold completed · local test only")}/>
      <span className="ptz-readout">PTZ ?</span>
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
    {object&&<div className="object-overlay" onClick={()=>setObject(false)}><section className="dialog" onClick={e=>e.stopPropagation()}><h2>Inspection identity</h2><p>No registered mission. Test layout only.</p><dl>{["Wind Farm","Turbine","Blade","Chamber","Inspector"].map(s=><div key={s}><dt>{s}</dt><dd>—</dd></div>)}</dl><button onClick={()=>setObject(false)} type="button">Close</button></section></div>}
    {menu&&<WorkingMenu onClose={()=>setMenu(false)} onMain={()=>setMenu(false)} onLighting={()=>leave(onLighting)} onStatus={()=>leave(()=>onStatus("Overview"))} onStartup={()=>leave(onStartup)} onLogout={onLogout}/>}
  </main>;
}
