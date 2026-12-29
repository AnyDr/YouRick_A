import { createContext, useContext, useState, type CSSProperties } from "react";
import {controlStatus} from "../../services/controlPresentation";
import { useDataRuntime, useLiveGroup } from "../../store/DataRuntimeProvider";
import type { StatusTab } from "../../screens/system_status/StatusWidgets";
import { useTestNumber } from "../indicators/TestReadout";
import { formatTestNumber } from "../indicators/testPresentation";

import { DJI_BATTERY_IDS, djiBatteryPresentation, STORAGE_IDS, SAFETY_IDS, safetyTrayPresentation, safetyTrayMark, type SafetyTrayMark, CAMERA_STATUS_IDS, cameraAvailability } from "../../screens/system_status/livePresentation";
import { piTelemetry, STARTUP_COMPUTING_IDS } from "../../screens/startup/startupStatus";

type Icon = "wifi" | "battery" | "safety" | "camera" | "compute" | "audio" | "menu";
function TrayIcon({kind,charge="—",mark="question"}: {kind:Icon;charge?:string;mark?:SafetyTrayMark}) {
  if(kind==="battery") return <svg viewBox="0 0 42 24" aria-hidden="true" className="tray-battery-icon"><rect x="1" y="3" width="36" height="18" rx="3"/><path d="M37 9h3v6h-3"/><text x="19" y="16" textAnchor="middle" fill="currentColor" stroke="none" fontSize="12">{charge}</text></svg>;
  return <svg viewBox="0 0 24 24" aria-hidden="true">
    {kind==="wifi"&&<><path d="M2 9a16 16 0 0 1 20 0M6 13a10 10 0 0 1 12 0M10 17a3 3 0 0 1 4 0"/><circle cx="12" cy="21" r="1" fill="currentColor" stroke="none"/></>}
    {kind==="safety"&&<><path d="M12 2 21 5.5V12c0 5-4 8.2-9 10-5-1.8-9-5-9-10V5.5Z"/>
      {mark==="check"?<path d="m7.5 12 3 3 6-6"/>:mark==="alert"?<><path d="M12 7.5v5.5"/><circle cx="12" cy="16.5" r=".75" fill="currentColor" stroke="none"/></>:<><path d="M9.5 9.5a2.5 2.5 0 1 1 3.8 2.1c-1 .6-1.3 1-1.3 2"/><circle cx="12" cy="16.5" r=".75" fill="currentColor" stroke="none"/></>}
    </>}
    {kind==="camera"&&<><path d="M3 7h5l2-3h4l2 3h5v13H3Z"/><circle cx="12" cy="13" r="4"/></>}
    {kind==="compute"&&<><rect x="5" y="5" width="14" height="14" rx="2"/><rect x="9" y="9" width="6" height="6" rx="1"/><path d="M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3"/></>}
    {kind==="audio"&&<><path d="M2 9h4l6-5v16l-6-5H2ZM15 9q5 3 0 6M18 5q8 7 0 14"/></>}
    {kind==="menu"&&<path d="M3 5h18M3 12h18M3 19h18"/>}
  </svg>;
}

type BatterySocId = "power.battery.a.soc"|"power.battery.b.soc";
function BatteryTrayButton({label,id,onStatus}:{label:string;id:BatterySocId;onStatus:()=>void}) {
  const soc=useTestNumber(id);
  const charge=formatTestNumber(id,soc);
  return <button onClick={onStatus} type="button" data-battery-tone="gray" aria-label={soc===null?label+" battery charge unknown":label+" "+charge+" TEST"}>
    <TrayIcon kind="battery" charge={charge}/><span>{label}{soc!==null?" · TEST":""}</span>
  </button>;
}

// Shared session-local requested volume; no OS volume or YAS hardware dispatch.
export const AudioDraftContext = createContext<{volume:number; onVolume:(value:number)=>void}>({volume:50,onVolume:()=>{}});

export function StatusTray({ onStatus, onMenu, onAudioOpenChange }: {
  onStatus: (tab: StatusTab) => void; onMenu?: () => void; onAudioOpenChange?: (open:boolean)=>void;
}) {
  const {volume,onVolume}=useContext(AudioDraftContext);
  const {sessionState,link,control}=useDataRuntime();
  const role=sessionState.role;
  const safetyAllowed=sessionState.workAllowed&&(role==="INSPECTOR"||role==="DEVELOPER");
  const dji=useLiveGroup(DJI_BATTERY_IDS,safetyAllowed);
  const djiBattery=djiBatteryPresentation(dji.status==="READY"&&link.status==="CONNECTED"?dji.records[DJI_BATTERY_IDS[0]]:null);
  const storage=useLiveGroup(STORAGE_IDS,sessionState.workAllowed);
  const computing=useLiveGroup(STARTUP_COMPUTING_IDS,sessionState.workAllowed);
  const safety=useLiveGroup(SAFETY_IDS,safetyAllowed);
  const cameras=useLiveGroup(CAMERA_STATUS_IDS,sessionState.workAllowed);
  const camera=cameraAvailability(cameras.records,CAMERA_STATUS_IDS,cameras.status==="READY"&&sessionState.workAllowed);
  const cameraButton=<button onClick={()=>onStatus("Vision")} type="button" aria-label={camera.detail} title={camera.detail} data-camera-state={camera.state}><TrayIcon kind="camera"/><span>CAM {camera.ready??"—"}/5</span></button>;
  const sys=safetyTrayPresentation(safety.records[SAFETY_IDS[0]],safetyAllowed&&link.status==="CONNECTED"&&safety.status==="READY");
  const pi=piTelemetry(computing.records,storage.records,sessionState.workAllowed&&link.status==="CONNECTED"&&computing.status==="READY"&&storage.status==="READY");
  const piButton=<button onClick={()=>onStatus("Computing")} type="button" data-pi-state={pi.state} aria-label={"Computing · "+pi.detail} title={pi.detail}><TrayIcon kind="compute"/><span>Computing</span></button>;
  const authority=controlStatus(role,control);
  const [audioOpen,setAudioOpen]=useState(false);
  const rssi=useTestNumber("network.wifi.rssi");
  function toggleAudio(open:boolean) {setAudioOpen(open);onAudioOpenChange?.(open);}
  if(role==="OBSERVER")return <div className="status-tray compact-tray" aria-label="Observer status tray">
    <div className="tray-group tray-link-group"><button type="button" onClick={()=>onStatus("Network")}><TrayIcon kind="wifi"/><span>Network</span></button></div>
    <div className="tray-group tray-health-group">{piButton}{cameraButton}</div>
    <div className="tray-group tray-operator-group">{onMenu&&<><span className="tray-role">OBSERVER</span><button type="button" aria-label="Menu" onClick={onMenu}><TrayIcon kind="menu"/><span>Menu</span></button></>}</div>
  </div>;
  return <>
    <div className="status-tray compact-tray" aria-label="Status tray">
      <div className="tray-group tray-link-group">
        <button onClick={()=>onStatus("Network")} type="button" aria-label={rssi===null?"Wi-Fi RSSI unknown":"Wi-Fi "+formatTestNumber("network.wifi.rssi",rssi)+" TEST"}><TrayIcon kind="wifi"/><span>{rssi===null?"Wi-Fi —":formatTestNumber("network.wifi.rssi",rssi)+" · TEST"}</span></button>
      </div>
      <div className="tray-group tray-power-group">
        <BatteryTrayButton label="Bat A" id="power.battery.a.soc" onStatus={()=>onStatus("Power")}/>
        <BatteryTrayButton label="Bat B" id="power.battery.b.soc" onStatus={()=>onStatus("Power")}/>
        <button onClick={()=>onStatus("Power")} type="button" data-battery-tone={djiBattery.tone} aria-label={"DJI battery · "+djiBattery.text} title={"DJI battery · "+djiBattery.text}><TrayIcon kind="battery" charge={djiBattery.charge}/><span>DJI</span></button>
        <button onClick={()=>onStatus("Power")} type="button" data-battery-tone="gray" aria-label="Remote battery charge unknown"><TrayIcon kind="battery"/><span>Remote</span></button>
      </div>
      <div className="tray-group tray-health-group">
        <button onClick={()=>onStatus("Events")} type="button" aria-label={"Safety · "+sys.label+" · "+sys.detail} title={sys.label+" · "+sys.detail} data-safety-tone={sys.tone}><TrayIcon kind="safety" mark={safetyTrayMark(sys.tone)}/><span>Safety</span></button>
        {cameraButton}
        {piButton}
      </div>
      <div className="tray-group tray-operator-group">
        <button type="button" className="tray-audio" onClick={()=>toggleAudio(!audioOpen)} aria-label="Audio volume preview" aria-expanded={audioOpen}><TrayIcon kind="audio"/><span>Audio</span></button>
        {onMenu && <><span className="tray-role">{role??"TEST"}{role&&<small data-control-status={authority}>{authority}</small>}</span><button type="button" aria-label="Menu" onClick={onMenu}><TrayIcon kind="menu"/><span>Menu</span></button></>}
      </div>
    </div>
    {audioOpen && <div className="audio-popup-overlay" onClick={()=>toggleAudio(false)} onKeyDown={e=>{if(e.key==="Escape")toggleAudio(false);}}>
      <section className="audio-popup" role="dialog" aria-label="Audio volume preview" onClick={e=>e.stopPropagation()}>
        <header><strong>Audio</strong><button type="button" onClick={()=>toggleAudio(false)} aria-label="Close audio">×</button></header>
        <label htmlFor="audio-draft-volume"><span>TEST volume</span><strong>{volume}%</strong></label>
        <input id="audio-draft-volume" type="range" min="0" max="100" step="1" value={volume} onChange={e=>onVolume(Number(e.currentTarget.value))} style={{"--volume":volume+"%"} as CSSProperties}/>
        <footer><small>Actual —</small><button type="button" onClick={()=>{toggleAudio(false);onStatus("Peripherals");}}>Diagnostics</button></footer>
      </section>
    </div>}
  </>;
}
