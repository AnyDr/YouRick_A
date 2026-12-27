import {useContext,useEffect,useLayoutEffect,useRef,useState,type ReactNode} from "react";
import {AudioDraftContext,StatusTray} from "../../components/navigation/StatusTray";
import {MissionBar,WorkingMenu,type ProgramView} from "../main_hud/MainHUD";
import {LightingSchematic,LightRange} from "../lighting_control/LightingControl";
import type {StatusTab} from "../system_status/StatusWidgets";
import {cameraOptions,cameraValue,changeCameras,settingsDirty,settingsTabs,validSettingsDraft,type CameraDraft,type SettingsDraft,type SettingsPreview,type SettingsTab} from "./SettingsDraft";

type Props={onDeveloper:()=>void;preview:SettingsPreview;onApply:(v:SettingsDraft)=>void;tab:SettingsTab;onTab:(t:SettingsTab)=>void;
  mission:ProgramView;onMission:(m:ProgramView)=>void;onBack:()=>void;onSetup?:()=>void;onMain:()=>void;onLighting:()=>void;onStatus:(t:StatusTab)=>void;onWheelProfile:()=>void;onArchive:()=>void;onStartup:()=>void;onLogout?:()=>void};
function Panel({title,children,className=""}:{title:string;children:ReactNode;className?:string}) {
  return <section className={"system-card settings-panel "+className}><h2>{title}</h2>{children}</section>;
}
function Metric({label,value}:{label:string;value:ReactNode}){return <div className="metric"><span>{label}</span><strong>{value}</strong></div>;}
function SelectField({label,value,options,onChange,disabled=false}:{label:string;value:string;options:readonly string[];onChange:(v:string)=>void;disabled?:boolean}) {
  return <label className="settings-field"><span>{label}</span><select value={value} onChange={e=>onChange(e.target.value)} disabled={disabled}>{!options.includes(value)&&<option disabled value={value}>{value}</option>}{options.map(v=><option key={v}>{v}</option>)}</select></label>;
}
function NumberField({label,value,unit,min,max,step,onChange}:{label:string;value:string;unit:string;min:number;max:number;step:number;onChange:(v:string)=>void}) {
  const invalid=!value.trim()||!Number.isFinite(Number(value))||Number(value)<min||Number(value)>max;
  return <label className="settings-field"><span>{label}<small>TEST range {min}–{max} {unit}</small></span><span className="settings-number"><input type="number" inputMode="decimal" min={min} max={max} step={step} value={value} aria-invalid={invalid} onChange={e=>onChange(e.target.value)}/><small>{unit}</small></span></label>;
}
function Toggle({label,checked,onChange}:{label:string;checked:boolean;onChange:(v:boolean)=>void}) {
  return <div className="settings-field"><span>{label}</span><button type="button" className={"settings-toggle"+(checked?" is-on":"")} role="switch" aria-checked={checked} aria-label={label} onClick={()=>onChange(!checked)}><i/>{checked?"ON":"OFF"}</button></div>;
}
function Range({label,value,onChange}:{label:string;value:number;onChange:(v:number)=>void}){return <LightRange title={label} value={value} min={0} max={100} step={1} unit="%" onChange={onChange}/>;}
const cameraLabels:Record<keyof CameraDraft,string>={format:"Image Format",resolution:"Resolution",quality:"JPEG Quality",exposure:"Exposure",gain:"Gain",whiteBalance:"White Balance",antiFlicker:"Anti-Flicker"};

export function SettingsScreen({preview,onApply,tab,onTab,mission,onMission,onBack,onSetup,onMain,onLighting,onStatus,onWheelProfile,onArchive,onStartup,onLogout,onDeveloper}:Props) {
  const [draft,setDraft]=useState(preview.values);
  const [menu,setMenu]=useState(false);
  const [leave,setLeave]=useState<(()=>void)|null>(null);
  const [camera,setCamera]=useState("All cameras");
  const [zones,setZones]=useState([0,1,2,3,4,5,6,7]);
  const [adjusting,setAdjusting]=useState(false);
  const frozen=useRef<number[]|null>(null);
  const [audioOpen,setAudioOpen]=useState(false);
  const content=useRef<HTMLDivElement>(null);
  const positions=useRef<Partial<Record<SettingsTab,number>>>({});
  const {volume,onVolume}=useContext(AudioDraftContext);
  const dirty=settingsDirty(draft,preview.values), valid=validSettingsDraft(draft);
  const running=mission.program==="RUN";
  const canApply=dirty&&valid&&mission.program==="IDLE"&&!adjusting;
  const ids=camera==="All cameras"?[0,1,2,3]:[Number(camera.slice(-1))-1];
  function patch<K extends keyof SettingsDraft>(key:K,value:SettingsDraft[K]){setDraft(prev=>({...prev,[key]:value}));}
  function update<K extends keyof SettingsDraft>(key:K,value:Partial<SettingsDraft[K]>) {setDraft(prev=>({...prev,[key]:{...prev[key],...value}}));}
  function navigate(action:()=>void){setMenu(false);if(dirty)setLeave(()=>action);else action();}
  function discard(){setDraft(preview.values);}
  function chooseTab(next:SettingsTab){if(content.current)positions.current[tab]=content.current.scrollTop;end();onTab(next);}
  useLayoutEffect(()=>{if(content.current)content.current.scrollTop=positions.current[tab]??0;},[tab]);
  function begin(){if(!frozen.current)frozen.current=[...zones];setAdjusting(true);}
  function end(){frozen.current=null;setAdjusting(false);}
  useEffect(()=>{
    const cancel=()=>{frozen.current=null;setAdjusting(false);};
    window.addEventListener("pointerup",cancel);window.addEventListener("pointercancel",cancel);window.addEventListener("blur",cancel);document.addEventListener("visibilitychange",cancel);
    return ()=>{window.removeEventListener("pointerup",cancel);window.removeEventListener("pointercancel",cancel);window.removeEventListener("blur",cancel);document.removeEventListener("visibilitychange",cancel);};
  },[]);
  function common(field:"brightness"|"cct") {if(!zones.length)return undefined;const v=draft.startup.zones[zones[0]][field];return zones.every(z=>draft.startup.zones[z][field]===v)?v:null;}
  function changeZone(field:"brightness"|"cct",v:number) {const selected=frozen.current??zones;setDraft(prev=>({...prev,startup:{...prev.startup,zones:prev.startup.zones.map((z,i)=>selected.includes(i)?{...z,[field]:v}:z)}}));}
  function searchLight(key:"mid"|"far",value:Partial<SettingsDraft["startup"]["mid"]>){setDraft(prev=>({...prev,startup:{...prev.startup,[key]:{...prev.startup[key],...value}}}));}
  function apply(){if(canApply)onApply(draft);}
  return <main className={"working-screen archive-screen settings-screen"+(running&&audioOpen?" audio-running":"")}>
    <StatusTray onStatus={t=>navigate(()=>onStatus(t))} onMenu={()=>setMenu(true)} onAudioOpenChange={setAudioOpen}/>
    <header className="archive-header"><h1>Settings</h1><button type="button" className="lighting-back" onClick={()=>navigate(onBack)}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19 12H5m7-7-7 7 7 7"/></svg>Back</button></header>
    <nav className="system-tabs archive-tabs settings-tabs" aria-label="Settings tabs">{settingsTabs.map(t=><button type="button" key={t} aria-current={tab===t?"page":undefined} onClick={()=>chooseTab(t)}>{t}</button>)}</nav>
    {running&&<div className={"archive-run"+(audioOpen?" audio-open":"")}><MissionBar mission={mission} onChange={onMission} blocked allowPause compact/><span>Apply unavailable while program is running.</span></div>}
    <div className="archive-scroll settings-scroll" ref={content} onScroll={e=>{positions.current[tab]=e.currentTarget.scrollTop;}}>
      {tab==="Operation"&&<div className="settings-grid">
        <Panel title="Inspection Parameters"><NumberField label="Capture interval" value={draft.operation.interval} unit="m" min={.1} max={5} step={.05} onChange={interval=>update("operation",{interval})}/><NumberField label="Default max speed" value={draft.operation.maxSpeed} unit="m/s" min={.05} max={1} step={.05} onChange={maxSpeed=>update("operation",{maxSpeed})}/><Metric label="Detailed inspection speed" value="50% · Developer"/><Toggle label="Record Mission Video" checked={draft.operation.recordVideo} onChange={recordVideo=>update("operation",{recordVideo})}/><small className="settings-note">CAM05 · Startup default, fixed at authorized START.</small></Panel>
        <Panel title="Mission Profile"><Metric label="Wheel profile" value="Unknown"/><Metric label="Apply class" value="IDLE_ONLY"/><Metric label="Actual registry / revision" value="Unavailable"/><p className="settings-note">New-mission defaults only. This TEST draft does not change the active mission, speed limit or recording state.</p></Panel>
      </div>}
      {tab==="Vision"&&<div className="settings-grid">
        <Panel title="Inspection Cameras" className="settings-vision-camera">
          <SelectField label="Camera selection" value={camera} options={["All cameras","CAM01","CAM02","CAM03","CAM04"]} onChange={setCamera}/>
          {(Object.keys(cameraOptions) as (keyof CameraDraft)[]).map(field=><SelectField key={field} label={cameraLabels[field]} value={cameraValue(draft.cameras,ids,field)} options={cameraOptions[field]} onChange={v=>patch("cameras",changeCameras(draft.cameras,ids,field,v))} disabled={field==="quality"&&ids.some(i=>draft.cameras[i].format!=="JPEG")}/>)}
          <Metric label="AF at capture" value="Required"/><small className="settings-note">TEST choices; actual camera capability unavailable.</small>
        </Panel>
        <div className="settings-stack"><Panel title="CAM05 · Stream"><SelectField label="Stream profile" value={draft.stream.profile} options={["360p / 15 FPS","720p / 30 FPS","1080p / 30 FPS"]} onChange={profile=>update("stream",{profile})}/><SelectField label="Bitrate" value={draft.stream.bitrate} options={["Auto","Profile"]} onChange={bitrate=>update("stream",{bitrate})}/><SelectField label="Exposure" value={draft.stream.exposure} options={["Auto","Manual"]} onChange={exposure=>update("stream",{exposure})}/><SelectField label="White balance" value={draft.stream.whiteBalance} options={["Auto","Daylight","Tungsten"]} onChange={whiteBalance=>update("stream",{whiteBalance})}/><Toggle label="Stream adaptation" checked={draft.stream.adaptation} onChange={adaptation=>update("stream",{adaptation})}/></Panel>
        <Panel title="PTZ Control"><Range label="Pan sensitivity" value={draft.motion.pan} onChange={pan=>update("motion",{pan})}/><Range label="Tilt sensitivity" value={draft.motion.tilt} onChange={tilt=>update("motion",{tilt})}/><Metric label="Dead zone / Expo" value="10% / 60% · Developer"/><Metric label="HOME return speed" value="Developer"/></Panel></div>
      </div>}
      {tab==="Motion"&&<div className="settings-grid">
        <Panel title="Motion Joystick"><Range label="Drive sensitivity" value={draft.motion.drive} onChange={drive=>update("motion",{drive})}/><Range label="Turn sensitivity" value={draft.motion.turn} onChange={turn=>update("motion",{turn})}/><Metric label="Drive / Turn dead zone" value="4 / 6 px · Developer"/><Metric label="Drive / Turn Expo" value="Profile"/><Metric label="Max turn rate" value="Profile"/><Metric label="Steering" value="Automotive"/><small className="settings-note">Reference tuning at 40 px throw, not qualified limits.</small></Panel>
        <div className="settings-stack"><Panel title="Wheel Profile"><Metric label="Installed" value="Unknown"/><button type="button" onClick={()=>navigate(onWheelProfile)}>Change Wheel Profile</button></Panel><Panel title="Slide · Mecanum preview"><Metric label="Max Slide Speed" value="50% of Max Speed · Developer"/><Metric label="Dead Zone / Expo" value="5 px / 50% · Developer"/><small className="settings-note">Shown for illustrative Mecanum layout; applied wheel type unknown.</small></Panel><Panel title="Terminal Profile"><Metric label="Joystick appearance" value="Developer"/><Metric label="Local TEST profile" value={draft.system.terminal}/></Panel></div>
      </div>}
      {tab==="Light / Audio"&&<div className="settings-grid">
        <Panel title="Lighting · Startup"><LightingSchematic draft={{...draft.startup,selected:zones}} adjusting={adjusting} onToggle={z=>{if(!frozen.current)setZones(prev=>prev.includes(z)?prev.filter(i=>i!==z):[...prev,z]);}}/>
          <div className="selection-actions"><button type="button" disabled={adjusting} onClick={()=>setZones([0,1,2,3,4,5,6,7])}>Select All</button><button type="button" disabled={adjusting} onClick={()=>setZones([])}>Clear</button></div>
          <LightRange title="Inspection brightness" value={common("brightness")} min={0} max={100} step={5} unit="%" disabled={!zones.length} onStart={begin} onEnd={end} onChange={v=>changeZone("brightness",v)}/>
          <LightRange title="Inspection CCT" value={common("cct")} min={2700} max={6500} step={100} unit=" K" gradient disabled={!zones.length} onStart={begin} onEnd={end} onChange={v=>changeZone("cct",v)}/>
          <small className="settings-note">Presets only · separate from runtime Lighting Control.</small></Panel>
        <div className="settings-stack"><Panel title="Search Lighting · Startup">{(["mid","far"] as const).map(key=><div key={key} className="settings-search-light"><Toggle label={key.toUpperCase()+" startup state"} checked={draft.startup[key].on} onChange={on=>searchLight(key,{on})}/><Range label={key.toUpperCase()+" brightness"} value={draft.startup[key].brightness} onChange={brightness=>searchLight(key,{brightness})}/></div>)}</Panel>
        <Panel title="YAS Audio"><Range label="Master volume · TEST live" value={volume} onChange={onVolume}/><Metric label="Actual volume" value="Unknown"/><Toggle label="Mute (draft)" checked={draft.audio.mute} onChange={mute=>update("audio",{mute})}/><SelectField label="Voice language" value={draft.audio.language} options={["English","Russian"]} onChange={language=>update("audio",{language})}/><button type="button" disabled>Preview sound</button><small className="settings-note">Volume shares the tray TEST value. Visual warnings remain active.</small></Panel></div>
      </div>}
      {tab==="Network"&&<div className="settings-grid">
        <Panel title="Operator Network"><Metric label="Robot Wi-Fi / Active adapter" value="Unknown"/><Metric label="Connection mode" value="Unknown"/><Metric label="Browser target" value={window.location.host}/><button type="button" disabled>Change Robot</button><small className="settings-note">Radio / AP configuration · Developer</small></Panel>
        <Panel title="External Network"><SelectField label="Saved network" value="Unavailable" options={["Unavailable"]} onChange={()=>{}} disabled/><label className="settings-field"><span>Password</span><input type="password" disabled placeholder="Unavailable" value="" readOnly/></label><div className="settings-actions">{["Scan Networks","Connect","Forget Network","Disconnect"].map(x=><button key={x} type="button" disabled>{x}</button>)}</div><small className="settings-note">External network management is not connected.</small></Panel>
        <Panel title="Export Server" className="settings-span"><Metric label="Server / Authorization" value="Unknown"/><Metric label="Last sync" value="—"/><button type="button" disabled>Test Connection</button></Panel>
      </div>}
      {tab==="System"&&<div className="settings-grid">
        <Panel title="General"><Metric label="Robot identity" value="YORIK-A · TEST"/><SelectField label="Interface language" value={draft.system.language} options={["English","Russian"]} onChange={language=>update("system",{language})}/><Metric label="Date & Time / RTC" value="Unknown"/><SelectField label="Time zone" value={draft.system.timezone} options={["Europe/Berlin","UTC","Europe/London"]} onChange={timezone=>update("system",{timezone})}/><Metric label="Time synchronization" value="Unknown"/><Metric label="Software version" value="0.1.11-dev"/></Panel>
        <Panel title="Appearance"><SelectField label="Theme" value={draft.system.theme} options={["Dark","Night Mode"]} onChange={theme=>update("system",{theme})}/><SelectField label="Font" value={draft.system.font} options={["Current","Inter","Roboto","IBM Plex Sans"]} onChange={font=>update("system",{font})}/><Toggle label="Crosshair" checked={draft.system.crosshair} onChange={crosshair=>update("system",{crosshair})}/><Metric label="HUD profile" value="Source maintained"/><SelectField label="Terminal profile" value={draft.system.terminal} options={["iPad mini","iPad A16","Desktop"]} onChange={terminal=>update("system",{terminal})}/><small className="settings-note">Crosshair applies to the Main HUD TEST view; other appearance preferences remain TEST.</small></Panel>
        <Panel title="Configuration · Developer" className="settings-span"><div className="settings-actions">{["Export config","Import config","Restore defaults"].map(x=><button key={x} type="button" disabled>{x}</button>)}</div></Panel>
      </div>}
    </div>
    <footer className="settings-footer"><div><strong>TEST revision {preview.revision}</strong><small className={dirty?"settings-dirty":""}>{!valid?"Invalid TEST numeric range":dirty?(mission.program==="IDLE"?"Unapplied TEST changes":"Unapplied · requires TEST IDLE"):"No pending TEST changes"} · Actual configuration unknown</small></div><div className="settings-actions"><button type="button" disabled={!dirty||adjusting} onClick={discard}>Discard</button><button type="button" className="settings-apply" disabled={!canApply} onClick={apply}>Apply TEST</button></div></footer>
    {menu&&<WorkingMenu current="settings" onDeveloper={()=>navigate(onDeveloper)} onSettings={()=>setMenu(false)} onClose={()=>setMenu(false)} onArchive={()=>navigate(onArchive)} onMain={()=>navigate(onMain)} onSetup={onSetup?()=>navigate(onSetup):undefined} onLighting={()=>navigate(onLighting)} onStatus={()=>navigate(()=>onStatus("Overview"))} onStartup={()=>navigate(onStartup)} onLogout={onLogout?()=>navigate(onLogout):undefined}/>}
    {leave&&<div className="overlay settings-leave" onClick={()=>setLeave(null)}><section className="dialog" role="dialog" aria-modal="true" aria-label="Unapplied TEST changes" onClick={e=>e.stopPropagation()}><h2>Unapplied changes</h2><p>Discard local TEST settings and leave? Actual robot configuration is unchanged.</p><div className="actions"><button type="button" onClick={()=>setLeave(null)}>Keep editing</button><button type="button" onClick={()=>{discard();leave();}}>Discard &amp; leave</button></div></section></div>}
  </main>;
}
