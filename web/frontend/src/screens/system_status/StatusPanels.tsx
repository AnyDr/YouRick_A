import { useEffect, useRef, useState, useId } from "react";
import { CameraFeed } from "../../components/media/LivePreview";
import { MediaViewer } from "../media_viewer/MediaViewer";
import { PhotoIcon } from "../main_hud/MainHUD";
import { type CameraId } from "../../services/previewVideo";
import { captureSettled, configurationSettled } from "../../services/controlChannel";
import { PROGRAM_IDS,readProgram } from "../../services/programState";
import { LightingSchematic } from "../lighting_control/LightingControl";
import { useDataRuntime, useLiveGroup } from "../../store/DataRuntimeProvider";
import { TestReadout } from "../../components/indicators/TestReadout";
import { DJI_BATTERY_IDS, DJI_POWER_IDS, MOTION_VELOCITY_IDS, MOTION_FEEDBACK_IDS, MOTION_STATUS_ID, MOTION_ESC_ID, MOTION_POSE_ID, WHEEL_NAMES, WHEEL_RPM_IDS, DJI_NAVIGATION_IDS, DJI_IMU_IDS, DJI_ATTITUDE_IDS, propulsionNumber, motionDiagnostics, wheelPresentation, encoderPose, unsignedZeroText, propulsionText, type PropulsionId, djiBatteryPresentation, COMPUTING_IDS, STORAGE_IDS, NETWORK_IDS, liveNumber, quality, fieldText, groupLabel, interfaces, networkProfile, SAFETY_IDS, safetyPresentation, CAMERA_STATUS_IDS, cameraAvailability, overviewGroupHealth, type OverviewHealth } from "./livePresentation";
import { Card, Metric, Metrics, Unknown, Source, dash, fmt, gib, elapsed, type StatusTab } from "./StatusWidgets";

const diagnosticIcons:Record<string,string>={
  Propulsion:"M4 6h4v12H4zM16 6h4v12h-4zM8 9h8M8 15h8M12 9v6",
  "Autonomous Power":"M3 7h17v10H3zM20 10h2v4h-2M7 12h8M11 8v8",
  Computing:"M7 7h10v10H7zM10 10h4v4h-4zM9 3v4M15 3v4M9 17v4M15 17v4M3 9h4M3 15h4M17 9h4M17 15h4",
  Vision:"M3 7h5l2-3h4l2 3h5v13H3zM16 13a4 4 0 1 1-8 0 4 4 0 0 1 8 0",
  Navigation:"M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18M16 8l-3 6-5 2 3-6z",
  Peripherals:"M4 6h16M4 12h16M4 18h16M8 3v6M16 9v6M10 15v6",
  Network:"M2 8q10-8 20 0M5 12q7-6 14 0M9 16q3-3 6 0M12 20v1",
  Storage:"M3 12l3-7h12l3 7v7H3zM3 12h18M16 16h2",
  "YAS Audio":"M3 9h4l5-4v14l-5-4H3zM15 9q5 3 0 6M18 5q8 7 0 14"
};
function DiagnosticIcon({name}:{name:string}) {
  return <svg className="diagnostic-icon" viewBox="0 0 24 24" aria-hidden="true"><path d={diagnosticIcons[name]??diagnosticIcons.Vision}/></svg>;
}
export function OverviewPanel({ onTab }: { onTab: (tab: StatusTab) => void }) {
  const {control,link,sessionState}=useDataRuntime();
  const allowed=sessionState.workAllowed&&(sessionState.role==="INSPECTOR"||sessionState.role==="DEVELOPER");
  const motion=useLiveGroup(MOTION_FEEDBACK_IDS,allowed);
  const navigation=useLiveGroup(DJI_NAVIGATION_IDS,allowed);
  const battery=useLiveGroup(DJI_BATTERY_IDS,allowed);
  const cameras=useLiveGroup(CAMERA_STATUS_IDS);
  const camera=cameraAvailability(cameras.records,CAMERA_STATUS_IDS,cameras.status==="READY"&&link.status==="CONNECTED");
  const dji=djiBatteryPresentation(battery.status==="READY"&&link.status==="CONNECTED"?battery.records[DJI_BATTERY_IDS[0]]:null);
  const velocity=propulsionText(MOTION_VELOCITY_IDS[0],motion.status==="READY"&&link.status==="CONNECTED"?motion.records[MOTION_VELOCITY_IDS[0]]:null);
  const motionCurrent=motion.status==="READY"&&link.status==="CONNECTED";
  const navCurrent=navigation.status==="READY"&&link.status==="CONNECTED";
  const diagnostic=motionDiagnostics(motionCurrent?motion.records[MOTION_STATUS_ID]:null);
  const wheels=WHEEL_RPM_IDS.filter(id=>propulsionNumber(id,motionCurrent?motion.records[id]:null)!==null).length;
  const attitude=DJI_ATTITUDE_IDS.every(id=>propulsionNumber(id,navCurrent?navigation.records[id]:null)!==null);
  const imu=DJI_IMU_IDS.every(id=>propulsionNumber(id,navCurrent?navigation.records[id]:null)!==null);
  const computing=useLiveGroup(COMPUTING_IDS);
  const storage=useLiveGroup(STORAGE_IDS);
  const safety=useLiveGroup(SAFETY_IDS);
  const sys=safetyPresentation(safety.records[SAFETY_IDS[0]],safety.status==="READY");
  const c=computing.records,s=storage.records;
  const cpu=c["system.cpu.utilization"],temp=c["system.cpu.temperature"],free=s["system.storage.free"];
  const connected=link.status==="CONNECTED";
  const osStatus=overviewGroupHealth(computing,connected);
  const cards: { title: string; tab: StatusTab; detail: string; status?: OverviewHealth }[] = [
    { title:"Propulsion", tab:"Motion", detail:wheels+"/4 wheels · "+velocity, status:!connected?"OFFLINE":diagnostic&&diagnostic.fault!=="NONE"?"FAULT":diagnostic?.running===false?"OFFLINE":diagnostic?.feedback&&wheels===4&&!velocity.startsWith("—")?"OK":diagnostic?.controlReady||wheels>0?"PARTIAL":"UNKNOWN" },
    { title:"Autonomous Power", tab:"Power", detail:"Makita A / B · DJI "+dji.charge, status:!connected?"OFFLINE":dji.soc===null?"UNKNOWN":"PARTIAL" },
    { title:"Computing", tab:"Computing", detail:fieldText(fmt(liveNumber(cpu),0,"%"),quality(cpu)) + " · " + fieldText(fmt(liveNumber(temp),1," °C"),quality(temp)), status:osStatus },
    { title:"Vision", tab:"Vision", detail:"CAM "+(camera.ready??"—")+"/5", status:!connected?"OFFLINE":camera.state==="READY"?"OK":camera.state==="PARTIAL"?"PARTIAL":camera.fault>0?"FAULT":camera.state==="UNAVAILABLE"?"OFFLINE":"UNKNOWN" },
    { title:"Navigation", tab:"Navigation", detail:"DJI IMU "+(imu?"LIVE":"—")+" · attitude "+(attitude?"LIVE":"—"), status:!connected?"OFFLINE":imu||attitude?"PARTIAL":"UNKNOWN" },
    { title:"Peripherals", tab:"Peripherals", detail:"ESP32 · PTZ · Lighting" },
    { title:"Network", tab:"Network", detail:"Web connection", status:connected?"OK":"OFFLINE" },
    { title:"Storage", tab:"Computing", detail:fieldText(gib(liveNumber(free))+" available",quality(free)), status:overviewGroupHealth(storage,connected) },
    { title:"YAS Audio", tab:"Peripherals", detail:"Playback service" },
  ];
  return <>
    <div className="status-banner"><strong><Unknown>SSM STATUS {sys.label}</Unknown></strong><span>{sys.detail}</span></div>
    <div className="overview-grid">
      {cards.map(card => <button key={card.title} type="button" className="overview-card" onClick={() => onTab(card.tab)}>
        <DiagnosticIcon name={card.title}/><div><strong>{card.title}</strong><span>{card.detail}</span></div><small data-health={card.status??"UNKNOWN"}>{card.status ?? "UNKNOWN"}</small>
      </button>)}
    </div>
    <Card title="Operation permissions">
      <div className="permission-grid">{["MANUAL","AUTO","INSPECT","PTZ","LIGHT","EXPORT"].map(label =>
        <div key={label}><strong>{label}</strong>{sys.denied&&label!=="EXPORT"?<span>NOT QUALIFIED</span>:<Unknown/>}</div>)}</div>
    </Card>
    <div className="system-source"><span>Control owner: {control.view?.owner_role??dash} · E-STOP: UNKNOWN · Uptime {fieldText(elapsed(liveNumber(c["system.uptime"])),quality(c["system.uptime"]))}</span><strong data-health={osStatus}>{osStatus}</strong></div>
  </>;
}

function BatteryCard({ title, battery, cells }: { title: string; battery:"a"|"b"|"dji"; cells?: boolean }) {
  const {sessionState,link}=useDataRuntime();
  const dji=useLiveGroup(DJI_POWER_IDS,battery==="dji"&&sessionState.workAllowed&&(sessionState.role==="INSPECTOR"||sessionState.role==="DEVELOPER"));
  const current=dji.status==="READY"&&link.status==="CONNECTED";
  const presentation=djiBatteryPresentation(current?dji.records[DJI_BATTERY_IDS[0]]:null);
  const read=(id:PropulsionId)=>propulsionText(id,current?dji.records[id]:null,false);
  return <Card title={title}>
    <div className="battery-readout"><div className="battery-outline" data-battery-tone={battery==="dji"?presentation.tone:"gray"}><span>{battery==="dji"?presentation.charge:<TestReadout id={`power.battery.${battery}.soc`}/>}</span></div>{battery==="dji"&&presentation.soc!==null?<span className="source-live">LIVE</span>:<Unknown/>}</div>
    <Metrics rows={battery==="dji"?[["Voltage (V)",read(DJI_POWER_IDS[1])],["Current (A)",read(DJI_POWER_IDS[2])],["Power (W) · calculated",read(DJI_POWER_IDS[4])],["Temperature (°C)",read(DJI_POWER_IDS[3])]]:[
      ["Voltage (V)",<TestReadout id={`power.battery.${battery}.voltage`} showUnit={false}/>],
      ["Current (A)",<TestReadout id={`power.battery.${battery}.current`} showUnit={false}/>],
      "Power (W)",["Temperature (°C)",<TestReadout id={`power.battery.${battery}.temperature`} showUnit={false}/>]
    ]}/>
    {cells && <div className="cell-grid">{[1,2,3,4,5].map(i => <div key={i}><strong>{dash}</strong><small>C{i}</small></div>)}</div>}
    {cells&&<Metric label="Cell Δ / protection"><Unknown/></Metric>}
  </Card>;
}
export function PowerPanel() {
  return <>
    <section className="power-domain"><h2>Batteries</h2><div className="system-grid">
      <BatteryCard title="Makita A · AUX" battery="a" cells/>
      <BatteryCard title="Makita B · AUX" battery="b" cells/>
      <BatteryCard title="DJI · Traction" battery="dji"/>
      <Card title="Remote · independent battery">
        <div className="battery-readout"><div className="battery-outline" data-battery-tone="gray"><span>— %</span></div><Unknown/></div>
        <Metric label="Charge state">—</Metric><p className="muted compact">Battery data not available from terminal.</p>
      </Card>
    </div></section>
    <section className="power-domain"><h2>Power management / distribution</h2>
      <Card title="YBMS / YPS · AUX"><Metrics rows={[[ "Diagnostic MCU",<Unknown/>],["A / B channels",<Unknown/>],["Hot-swap readiness",<Unknown/>],"Protection events","VBAT (V)","Source current / power","Estimated runtime","Pi 5 / Peripherals / 12 V"]}/></Card>
    </section>
  </>;
}
const wheelProfiles=[
  {name:"DJI Mecanum",type:"Mecanum"},{name:"goBILDA GripForce Mecanum",type:"Mecanum"},
  {name:"goBILDA GripForce Gecko",type:"Skid Steering"},{name:"All-Terrain",type:"Skid Steering"}
];
function WheelGlyph({mecanum}:{mecanum:boolean}) {
  return <svg className="wheel-glyph" viewBox="0 0 64 64" aria-hidden="true">
    <rect x="14" y="6" width="36" height="52" rx="13" fill="#263544" stroke="#94a3b8" strokeWidth="2"/>
    {[14,23,32,41,50].map(y=><path key={y} d={mecanum?"M17 "+(y+5)+"L47 "+(y-5):"M17 "+y+"h30"} stroke="#cbd5e1" strokeWidth="4" strokeLinecap="round"/>)}
  </svg>;
}
export function MotionPanel({initialPicker=false}:{initialPicker?:boolean}) {
  const {sessionState,link,control,resetMotionFault}=useDataRuntime();
  const allowed=sessionState.workAllowed&&(sessionState.role==="INSPECTOR"||sessionState.role==="DEVELOPER");
  const motion=useLiveGroup(MOTION_FEEDBACK_IDS,allowed);
  const current=motion.status==="READY"&&link.status==="CONNECTED";
  const read=(id:PropulsionId)=>propulsionText(id,current?motion.records[id]:null,false);
  const diagnostic=motionDiagnostics(current?motion.records[MOTION_STATUS_ID]:null);
  const raw=current?motion.records[MOTION_ESC_ID]:null;
  const fault=diagnostic?.phase==="FAULT"&&diagnostic.fault!=="NONE";
  const reset=control.motionFaultReset;
  const resetReady=!!diagnostic&&fault&&diagnostic.running&&diagnostic.controlReady&&diagnostic.faultRearmReady;
  const resetAllowed=allowed&&current&&control.connected&&!!control.view?.owned&&
    !control.view.link_warning&&!control.view.protection_active&&!!control.view.motion_speed&&resetReady;
  const [resetNotSent,setResetNotSent]=useState(false);
  const resetPending=fault&&reset?.phase==="SENDING";
  const resetTone=fault?"red":diagnostic&&diagnostic.fault==="NONE"?"green":"gray";
  const [picker,setPicker]=useState(initialPicker);
  const [candidate,setCandidate]=useState<string|null>(null);
  return <>
    <div className="status-banner"><strong>Wheel profile · DJI Mecanum <small className="muted">(configured)</small></strong><button type="button" onClick={()=>{setCandidate(null);setPicker(true);}}>View profiles</button></div>
    <div className="system-grid motion-grid">
      <div className="stack">
        <Card title="Chassis · encoder RPM">
          <div className="chassis-label">FRONT ↑</div>
          <div className="chassis-grid rover-top">
            {(["FL","FR","RL","RR"] as const).map(w=>{
              const item=wheelPresentation(w,current?motion.records[WHEEL_RPM_IDS[WHEEL_NAMES.indexOf(w)]]:null,raw);
              return <div className={"wheel-card wheel-"+w} key={w}><strong>{w}</strong><small>{item.text}</small><small>{item.direction}</small></div>;
            })}
            <div className="chassis-centre rover-body"><svg viewBox="0 0 120 200" role="img" aria-label="Rover top view, front upwards">
              <rect x="23" y="12" width="74" height="176" rx="14" fill="#233649" stroke="#91a5b8" strokeWidth="2"/>
              <path d="M43 32h34l-17-12z" fill="#91a5b8"/>
              <path d="M14 43h92M14 157h92" stroke="#7890a6" strokeWidth="4"/>
              {[[4,22,1],[96,22,-1],[4,136,-1],[96,136,1]].map(([x,y,d],i)=><g key={i} transform={"translate("+x+" "+y+")"}>
                <rect width="20" height="42" rx="5" fill="#364b5e" stroke="#a5b6c6"/>
                {[7,17,27,37].map(v=><path key={v} d={"M3 "+(v+3*d)+"L17 "+(v-3*d)} stroke="#b3c5d6" strokeWidth="2.5"/>)}
              </g>)}
              <rect x="35" y="73" width="50" height="54" rx="6" fill="#121d29" stroke="#64748b"/>
              <text x="60" y="96" textAnchor="middle" fill="#dbe6ef" fontSize="11">DJI MC</text>
              <text x="60" y="109" textAnchor="middle" fill="#94a3b8" fontSize="8">CAN</text>
            </svg><small>{diagnostic?.phase??"UNKNOWN"}</small></div>
          </div>
          <div className="motion-reset-area">
            <button type="button" className="motion-reset-button" data-tone={resetTone}
              data-pending={!!resetPending} disabled={!resetAllowed||reset?.phase==="SENDING"}
              aria-busy={!!resetPending} onClick={()=>setResetNotSent(!resetMotionFault())}>
              <span className="motion-reset-indicator" aria-hidden="true"/>
              {resetPending?"Resetting…":fault?"Reset":resetTone==="green"?"No faults":"Status unavailable"}
            </button>
            {allowed&&fault&&!resetReady&&<p className="muted compact">Waiting for the command transport and protective STOP transmission.</p>}
            {allowed&&fault&&resetNotSent&&<p role="status" className="muted compact">Reset not confirmed. Check control connection and pending operations.</p>}
            {allowed&&fault&&reset&&!resetNotSent&&<p role="status" className="muted compact">{reset.phase==="ADMITTED"?
              "Reset request admitted. Current LIVE fault is authoritative.":
              reset.phase==="SENDING"?"Awaiting SCH admission…":
              reset.phase==="UNCONFIRMED"?"Reset outcome unconfirmed. Check current LIVE fault.":
              "Reset rejected: "+reset.code}</p>}
          </div>
          <details><summary>Raw ESC feedback</summary>
            {WHEEL_NAMES.map(w=>{
              const item=wheelPresentation(w,null,raw).details;
              return <Metric key={w} label={w}>{item?item.rpm+" RPM · "+item.angle+" counts · stamp "+item.stamp+" · state "+item.state:dash}</Metric>;
            })}
          </details>
        </Card>
      </div>
      <div className="stack">
        <Card title="Kinematics"><Metrics rows={[["Wheel diameter (mm)","100 · configured"],"Requested speed (m/s)",["Actual longitudinal speed (m/s)",read(MOTION_VELOCITY_IDS[0])],["Lateral speed (m/s)",read(MOTION_VELOCITY_IDS[1])],["Yaw rate (°/s)",read(MOTION_VELOCITY_IDS[2])],["Blade Station (m)",<TestReadout id="motion.blade_station" showUnit={false}/>],"Start Offset (m)","Speed limit (m/s)"]}/></Card>
        <Card title="CAN / Motion Controller"><Metrics rows={[
          ["Owner phase",diagnostic?.phase??dash],["Fault",diagnostic?.fault??dash],
          ["Driver transport",diagnostic?diagnostic.running?"RUNNING":"STOPPED":dash],
          ["Command readiness",diagnostic?diagnostic.controlReady?"READY":"NOT READY":dash],
          ["Feedback",diagnostic?<span className={diagnostic.feedback?undefined:"motion-feedback-warning"}>{diagnostic.feedback?"CURRENT":"DEGRADED"}</span>:dash],
          ["ESC feedback",diagnostic?diagnostic.esc?"CURRENT":"NOT CURRENT":dash],
          ["Encoder estimate",diagnostic?diagnostic.encoder?"VALID":"NOT VALID":dash],
          ["Protective STOP transmission",diagnostic?.stopDispatched?"SENT":"UNCONFIRMED"],
          ["Encoder stop evidence",diagnostic?.stop?"OBSERVED":"UNCONFIRMED"],
          ["TX failures",diagnostic?.txFailures??dash],["RX read errors",diagnostic?.rxErrors??dash],
          ["Invalid CRC",diagnostic?.crcErrors??dash],["RX / TX overflows",diagnostic?(diagnostic.rxOverflows??dash)+" / "+(diagnostic.txOverflows??dash):dash],
          ["Expired TX",diagnostic?.expired??dash]
        ]}/>

        </Card>
      </div>
    </div>
    {picker&&<div className="overlay" onClick={()=>setPicker(false)}><section className="dialog wheel-picker" role="dialog" aria-modal="true" aria-label="Wheel profile preview" onClick={e=>e.stopPropagation()}>
      <h2>Wheel Profile · TEST</h2><p className="muted">Configured profile: DJI Mecanum · 100 mm. Other profiles are illustrative.</p>
      <div className="wheel-options">{wheelProfiles.map(w=><button type="button" key={w.name} aria-pressed={candidate===w.name} onClick={()=>setCandidate(w.name)}>
        <WheelGlyph mecanum={w.type==="Mecanum"}/><div><strong>{w.name}</strong><small>{w.type} · {w.type==="Mecanum"?"Forward / Turn / Slide":"Forward / Turn"}</small></div>
      </button>)}</div>
      <p className="muted">Applying requires confirmed stationary chassis, inactive program and authorized configuration service.</p>
      <div className="actions"><button type="button" onClick={()=>setPicker(false)}>Close</button><button type="button" disabled>Apply profile</button></div>
    </section></div>}
  </>;
}
const VISION_CAMERAS:readonly CameraId[]=["CAM05","CAM01","CAM02","CAM03","CAM04"];
const CAMERA_IDS=CAMERA_STATUS_IDS;
const VISION_CONFIG_IDS=["vision.configuration.capture_preset"] as const;
const CAMERA_DESIGN:Record<CameraId,string>={CAM05:"IADIY UVC",CAM01:"Camera Module 3",CAM02:"Camera Module 3",CAM03:"Camera Module 3",CAM04:"Camera Module 3"};
const CAMERA_LINKS:Record<CameraId,string>={CAM05:"UVC · Course / PTZ",CAM01:"Pi 5 / CSI",CAM02:"Pi 5 / CSI",CAM03:"Pi Zero / USB Ethernet",CAM04:"Pi Zero / USB Ethernet"};
const MEDIA_ID=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
export function VisionPanel() {
  const {sessionState,control,capturePhoto,captureGroup,selectCapturePreset}=useDataRuntime();
  const observer=sessionState.role==="OBSERVER",developer=sessionState.role==="DEVELOPER";
  const allowed=!observer&&sessionState.workAllowed;
  const cameras=useLiveGroup(CAMERA_IDS);
  const programGroup=useLiveGroup(PROGRAM_IDS,allowed);
  const program=readProgram(programGroup.records[PROGRAM_IDS[0]]);
  const [selected,setSelected]=useState<CameraId|null>(null);
  const [viewer,setViewer]=useState<{id:string;camera:CameraId}|null>(null);
  const [targets,setTargets]=useState<CameraId[]>(["CAM01"]);
  const [localError,setLocalError]=useState("");
  const [dismissedResult,setDismissedResult]=useState<string|null>(null);
  const config=useLiveGroup(VISION_CONFIG_IDS);
  const configRecord=config.records[VISION_CONFIG_IDS[0]];
  const configValue=config.status==="READY"&&configRecord?.source==="LIVE"&&configRecord.validity==="VALID"&&
    configRecord.value&&typeof configRecord.value==="object"&&!Array.isArray(configRecord.value)?
    configRecord.value as Record<string,unknown>:null;
  const configRevision=Number(configValue?.configuration_revision);
  const confirmedPreset=typeof configValue?.preset_id==="string"&&Number.isSafeInteger(configValue.preset_revision)&&
    Number.isSafeInteger(configRevision)&&configRevision>0?configValue.preset_id+"@"+configValue.preset_revision:"";
  const configResult=control.configuration;
  const configPending=!!configResult&&!configurationSettled(configResult);
  // A receipt does not substitute for the authoritative SDH projection.
  const configAwaitingState=configResult?.state==="COMPLETED"&&!!configResult.active&&
    configRevision<configResult.active.revision;
  const presetKey=(p:{preset_id:string;preset_revision:number})=>p.preset_id+"@"+p.preset_revision;
  const presets=control.capturePresets??[];
  const preset=presets.find(p=>presetKey(p)===confirmedPreset&&p.camera_ids.length>0);
  const draft=preset;
  const group=control.captureGroup;
  const pendingGroup=!!group?.results.some(r=>!captureSettled(r));
  const autoOpen=useRef(false);
  const result=control.capture;
  const resultKey=group?group.id+":"+(!pendingGroup?"settled":"pending"):result?result.request_id+":"+(captureSettled(result)?result.state:"pending"):null;
  const showResults=!!resultKey&&dismissedResult!==resultKey;
  const [elapsedMs,setElapsedMs]=useState(0);
  const started=group?.started_at_ms??result?.started_at_ms;
  const timing=allowed&&started!==undefined&&(pendingGroup||!!result&&!captureSettled(result));
  useEffect(()=>{
    if(!timing||started===undefined)return;
    const update=()=>setElapsedMs(Math.max(0,performance.now()-started));
    update();const tick=setInterval(update,100);
    return ()=>clearInterval(tick);
  },[timing,started]);
  const receiptId=result?.state==="COMPLETED"?result.original_media_id:undefined;
  useEffect(()=>{
    if(!receiptId||!MEDIA_ID.test(receiptId)||!allowed)return;
    if(autoOpen.current){autoOpen.current=false;setSelected(null);setViewer({id:receiptId,camera:result?.camera_id??"CAM01"});}
  },[receiptId,allowed,result?.camera_id]);
  useEffect(()=>{if(!allowed){setViewer(null);autoOpen.current=false;}},[allowed]);
  function observation(id:CameraId){
    const row=cameras.records["camera."+id.toLowerCase()+".status"];
    const value=row?.source==="LIVE"&&row.validity==="VALID"&&cameras.status==="READY"&&row.value&&typeof row.value==="object"&&!Array.isArray(row.value)?row.value as Record<string,unknown>:null;
    const label=value?String(value.state??"UNKNOWN"):(row?.validity??"UNINITIALIZED");
    return {value,label,ready:cameraAvailability(cameras.records,["camera."+id.toLowerCase()+".status"],cameras.status==="READY").ready===1,stream:value?.preview_state==="STREAMING"};
  }
  const active=selected?observation(selected):null;
  const enabled=selected==="CAM01"&&active?.stream===true&&sessionState.workAllowed;
  const canCapture=allowed&&program?.mode==="MAN"&&program.program==="IDLE"&&
      !!control.view?.owned&&!control.view.link_warning&&!control.view.protection_active&&(!result||captureSettled(result))&&!pendingGroup&&!configPending&&!configAwaitingState;
  const captureHint=configPending||configAwaitingState?"Preset change awaiting confirmation":!preset?"Active preset unavailable":!allowed?"Session unavailable":
    !control.view?.owned?"Control Ownership required":control.view.link_warning||control.view.protection_active?"Control restricted":
    program?.mode!=="MAN"||program.program!=="IDLE"?"MAN / IDLE required":
    pendingGroup||result&&!captureSettled(result)?"Previous capture awaiting confirmed outcome":"";
  const canPhoto=canCapture&&!!selected&&!!preset?.camera_ids.includes(selected)&&active?.ready===true;
  const canSelect=allowed&&program?.program==="IDLE"&&!!control.view?.owned&&
    !control.view.link_warning&&!control.view.protection_active&&!pendingGroup&&
    (!result||captureSettled(result))&&!configPending&&!configAwaitingState&&!!preset;
  const configNotice=configResult&&configurationSettled(configResult)&&configResult.state!=="COMPLETED"?configResult.reason:"";
  const toolbarNotice=!presets.length?"No operational preset catalogue available":captureHint;
  const presetLabel=(p:NonNullable<typeof draft>)=>p.label??presetKey(p);
  function shoot(groupRequest:boolean){
    setLocalError("");autoOpen.current=!groupRequest;
    if(!preset||!(groupRequest?captureGroup(targets,preset):selected&&capturePhoto(selected,preset))){
      autoOpen.current=false;setLocalError("Capture not confirmed. Check Control status below; no automatic retry.");
    }
  }
  const toggleTarget=(id:CameraId)=>setTargets(previous=>previous.includes(id)?previous.filter(c=>c!==id):VISION_CAMERAS.filter(c=>c===id||previous.includes(c)));

  return <>
    <article className="system-card vision-controls">
      <div className="vision-row">
      {VISION_CAMERAS.map(id=>{
        const item=observation(id);
        const tone=item.ready?"ready":item.value?.error_code?"error":item.value?"observed":"unknown";
        return <div key={id} className={"vision-camera-cell "+tone}>
          {!observer&&<button type="button" className="vision-check" aria-label={"Select "+id} aria-pressed={targets.includes(id)}
            disabled={!allowed||timing} onClick={()=>toggleTarget(id)}>{targets.includes(id)?"✓":""}</button>}
          <button type="button" className="vision-camera" onClick={()=>{setLocalError("");setSelected(id);}} aria-label={"Open "+id}>
            <DiagnosticIcon name="Vision"/><strong>{id}</strong><small>{item.label}</small>
          </button>
        </div>;
      })}
      </div>
      {!observer&&<div className="vision-presets">
      <div className="vision-settings-row">
      <div className="vision-preset-actions"><select aria-label="Capture preset" title="Nominal white balance reference, not measured illumination" value={confirmedPreset} disabled={!canSelect}
        onChange={event=>{const next=presets.find(p=>presetKey(p)===event.target.value);if(next){
          setLocalError("");if(!selectCapturePreset(next,configRevision))setLocalError("Preset change not confirmed. No automatic retry.");
        }}}><option value="" disabled>Active preset unavailable</option>{presets.map(p=><option key={presetKey(p)} value={presetKey(p)}>{presetLabel(p)}</option>)}</select>
      {draft&&<dl className="vision-preset-values" aria-label="Configured capture parameters"><div><dt title="Resolution">Res.</dt><dd>{draft.resolution.join(" × ")}</dd></div><div><dt>Exposure</dt><dd>{(draft.exposure_us/1000).toFixed(1)} ms</dd></div><div><dt title="Analogue gain">Gain</dt><dd>{draft.analogue_gain.toFixed(3)}</dd></div><div><dt title="White balance gains (red / blue)">WB R/B</dt><dd>{draft.colour_gains?.join(" / ")??"Automatic"}</dd></div></dl>}
      </div>
      <div className="vision-capture-toolbar actions"><button type="button" disabled={!allowed||timing} onClick={()=>setTargets([...VISION_CAMERAS])}>Select all</button>
          <button type="button" disabled={!allowed||timing||!targets.length} onClick={()=>setTargets([])}>Clear</button>
          <button className="vision-photo" type="button" disabled={!canCapture||!preset||!targets.length} onClick={()=>shoot(true)}><PhotoIcon/>Photo ({targets.length})</button></div>
      </div>
      {(toolbarNotice||configNotice)&&<p className="vision-toolbar-status muted" role="status">{toolbarNotice}{toolbarNotice&&configNotice?" · ":""}{configNotice}</p>}
      </div>}
      {!observer&&(localError||control.captureError)&&<p className="vision-notice" role="status">{control.captureError??localError}</p>}
    </article>
    <Card title="Camera information">
      <div className="vision-detail-grid">{VISION_CAMERAS.map(id=>{
        const item=observation(id);return <div key={id} className="vision-detail">
          <strong>{id}</strong><small>{CAMERA_LINKS[id]}</small>
          <dl><dt>Design</dt><dd>{CAMERA_DESIGN[id]}</dd><dt>Detected</dt><dd>{item.value?.model?String(item.value.model):"—"}</dd>
          <dt>State</dt><dd>{item.label}</dd><dt>Preview</dt><dd>{item.value?.preview_state?String(item.value.preview_state):"—"}</dd>
          {developer&&<><dt>Device owned</dt><dd>{item.value?.owns_device===true?"YES":item.value?.owns_device===false?"NO":"—"}</dd>
          <dt>Capture ready</dt><dd>{item.value?.capture_ready===true?"YES":item.value?.capture_ready===false?"NO":"—"}</dd></>}
          {item.value?.error_code!=null&&<><dt>Error</dt><dd>{String(item.value.error_code)}</dd></>}</dl>
        </div>;
      })}</div>
      {developer&&<p className="muted compact">AF / lens, actual exposure / gain / WB, stream FPS / age, running counts and remote-node telemetry: not available in the current LIVE contract.</p>}
    </Card>
    {!observer&&showResults&&<article className="system-card vision-results">
      <div className="vision-results-header"><h2>Capture results</h2><button type="button" onClick={()=>setDismissedResult(resultKey)} aria-label="Close capture results">Close</button></div>
      {group&&<div role="status"><p>{group.results.filter(r=>r.state==="COMPLETED").length}/{group.results.length} saved · {group.settled_ms!==undefined?group.settled_ms.toFixed(1)+(group.results.every(r=>r.state==="COMPLETED")?" ms (all saves confirmed)":" ms (all outcomes received)"):timing?Math.round(elapsedMs)+" ms (awaiting outcomes)":"Outcome unconfirmed"}</p>
        {group.results.map(r=><div key={r.request_id} className="vision-result"><strong>{r.camera_id} · {r.state}</strong><span>{r.error_code??r.reason??""}{r.confirmation_ms!==undefined?" · "+r.confirmation_ms.toFixed(1)+" ms (confirmed save)":!captureSettled(r)&&timing?" · "+Math.round(elapsedMs)+" ms (awaiting result)":""}</span>
          {allowed&&r.original_media_id&&r.camera_id&&<button type="button" onClick={()=>setViewer({id:r.original_media_id!,camera:r.camera_id!})}>View</button>}</div>)}</div>}
      {result&&<div role="status" className="vision-result"><strong>{result.camera_id??"CAM01"} · {result.state}</strong><span>{result.error_code??result.reason??""}{result.confirmation_ms!==undefined?" · "+result.confirmation_ms.toFixed(1)+" ms (request → confirmed save)":timing?" · "+Math.round(elapsedMs)+" ms (awaiting result)":""}</span>
        {allowed&&receiptId&&<button type="button" onClick={()=>setViewer({id:receiptId,camera:result.camera_id??"CAM01"})}>View</button>}</div>}
    </article>}
    {selected&&<div className="overlay vision-overlay"><section className="dialog vision-dialog" role="dialog" aria-modal="true" aria-label={selected+" camera"}>
      <header className="vision-dialog-heading"><div><h2>{selected}</h2><span>{CAMERA_LINKS[selected]} · {CAMERA_DESIGN[selected]}</span></div><strong className={active?.ready?"source-live":"muted"}>{active?.label}</strong></header>
      <div className="vision-dialog-feed"><CameraFeed key={selected} camera={selected} live enabled={enabled}
        sourceLabel={active?.value?.preview_state?String(active.value.preview_state):active?.label}/></div>
      {!observer&&result&&selected===(result.camera_id??"CAM01")&&<p role="status">{result.state}{result.error_code?" · "+result.error_code:""}</p>}
      {!observer&&<div className="vision-dialog-status"><span>{preset?presetLabel(preset):"No confirmed preset"}</span>
        <span>{captureHint||(!canPhoto?"Camera or preset unavailable":"Ready for diagnostic photo")}</span></div>}
      {!observer&&(localError||control.captureError)&&<p className="vision-notice" role="status">{control.captureError??localError}</p>}
      <div className="actions">{!observer&&<button className="vision-photo" type="button" disabled={!canPhoto}
        onClick={()=>shoot(false)} aria-label="Photo"><PhotoIcon/>Photo</button>}
        <button type="button" onClick={()=>{autoOpen.current=false;setSelected(null);}}>Close</button></div>
    </section></div>}
    {viewer&&allowed&&<div className="vision-viewer"><MediaViewer onClose={()=>setViewer(null)} readOnly
      media={{id:viewer.id,kind:"photo",src:"/api/v1/media/"+viewer.id+"/playback",width:4608,height:2592,label:viewer.camera+" · Diagnostic photo"}}/></div>}
  </>;
}
export function NavigationPanel() {
  const {sessionState,link}=useDataRuntime();
  const navigation=useLiveGroup(DJI_NAVIGATION_IDS,sessionState.workAllowed&&(sessionState.role==="INSPECTOR"||sessionState.role==="DEVELOPER"));
  const current=navigation.status==="READY"&&link.status==="CONNECTED";
  const read=(id:PropulsionId)=>propulsionText(id,current?navigation.records[id]:null,false);
  const attitude=DJI_ATTITUDE_IDS.map(id=>propulsionNumber(id,current?navigation.records[id]:null));
  const horizonId=useId();
  const [roll,pitch]=attitude;
  const pose=encoderPose(current?navigation.records[MOTION_POSE_ID]:null);
  return <div className="system-grid">
    <Card title="Clearance (m)">
      <div className="clearance-grid"><span className="clearance-front">FRONT<br/><TestReadout id="navigation.clearance.front" showUnit={false}/></span><span className="clearance-left">LEFT<br/><TestReadout id="navigation.clearance.left" showUnit={false}/></span>
        <div className="clearance-body">YORIK</div><span className="clearance-right">RIGHT<br/><TestReadout id="navigation.clearance.right" showUnit={false}/></span><span className="clearance-rear">REAR<br/><TestReadout id="navigation.clearance.rear" showUnit={false}/></span></div>
      <p className="muted compact">Actual clearance unknown · No qualified clearance data</p>
    </Card>
    <Card title="Attitude · DJI MC">
      <div className="attitude-placeholder"><svg className="artificial-horizon" viewBox="0 0 200 200" role="img" aria-label="DJI local artificial horizon">
        <defs><clipPath id={horizonId}><circle cx="100" cy="100" r="85"/></clipPath></defs>
        <circle cx="100" cy="100" r="96" fill="#121d29" stroke="#64748b" strokeWidth="2"/>
        <g clipPath={"url(#"+horizonId+")"}>
          {roll!==null&&pitch!==null?<g transform={"rotate("+(-roll)+" 100 100)"}>
            <g transform={"translate(0 "+(Math.max(-90,Math.min(90,pitch))*1.6)+")"}>
              <rect x="-200" y="-300" width="600" height="400" fill="#3275a8"/>
              <rect x="-200" y="100" width="600" height="400" fill="#94613d"/>
              <path d="M-200 100H400" stroke="#fff" strokeWidth="2"/>
              {[-30,-20,-10,10,20,30].map(v=><g key={v}><path d={"M"+(v%20===0?78:88)+" "+(100-v*1.6)+"H"+(v%20===0?122:112)} stroke="#fff" strokeWidth="1.5"/><text x="74" y={104-v*1.6} textAnchor="end" fill="#fff" fontSize="9">{Math.abs(v)}</text></g>)}
            </g>
          </g>:<text x="100" y="80" textAnchor="middle" fill="#94a3b8" fontSize="12">NO DATA</text>}
          <path d="M43 100H80L100 112 120 100H157M100 92v5" fill="none" stroke="#facc15" strokeWidth="3" strokeLinejoin="round"/>
        </g>
        <circle cx="100" cy="100" r="85" fill="none" stroke="#94a3b8"/>
        {[-60,-45,-30,-15,0,15,30,45,60].map(v=><path key={v} d="M100 7v9" stroke="#dbe6ef" strokeWidth="2" transform={"rotate("+v+" 100 100)"}/>)}
        <path d="M94 3h12l-6 10z" fill="#facc15"/>
      </svg><strong>{roll!==null&&pitch!==null?"LIVE · DJI SOURCE":"NO COMPLETE DJI ATTITUDE"}</strong></div>
      <Metrics rows={[["Roll (°)",read(DJI_ATTITUDE_IDS[0])],["Pitch (°)",read(DJI_ATTITUDE_IDS[1])],["Yaw (°)",read(DJI_ATTITUDE_IDS[2])]]}/>
      <p className="muted compact">DJI local frame · not fused orientation or absolute heading.</p>
    </Card>
    <Card title="DJI MC IMU">
      <Metrics rows={["X","Y","Z"].flatMap((axis,i):[string,string][]=>[
        ["Acceleration "+axis+" (m/s²)",read(DJI_IMU_IDS[i*2])],
        ["Angular velocity "+axis+" (°/s)",read(DJI_IMU_IDS[i*2+1])]
      ])}/>
    </Card>
    <Card title="Livox / Navigation"><Metrics rows={[["LiDAR data",<Unknown/>],"Point rate (pts/s)","Data age (ms)","LiDAR IMU","Processing latency (ms)",["Fused pose validity",<Unknown/>],["Navigation service",<Unknown/>],"Reference / uncertainty"]}/></Card>
    <Card title="Fused orientation · unqualified">
      <Metrics rows={[["Roll (°)",<TestReadout id="navigation.attitude.roll" showUnit={false}/>],["Pitch (°)",<TestReadout id="navigation.attitude.pitch" showUnit={false}/>],["Yaw (°)",<TestReadout id="navigation.attitude.yaw" showUnit={false}/>]]}/>
      <p className="muted compact">No qualified fused orientation data.</p>
    </Card>
    <Card title="Local encoder odometry">
      <Metrics rows={[["X (m)",pose?unsignedZeroText(pose.x,2):dash],["Y (m)",pose?unsignedZeroText(pose.y,2):dash],["Yaw (rad)",pose?unsignedZeroText(pose.yaw,3):dash]]}/>
      <p className="muted compact">Relative encoder estimate · not blade station or absolute position.</p>
    </Card>
  </div>;
}
export function PeripheralsPanel() {
  return <>
    <div className="system-grid">
      <Card title="ESP32-S3"><Metrics rows={[["UART / firmware",<Unknown/>],"Core 0 / 1 (%)",["Chip temp (°C)",<TestReadout id="peripherals.esp32.temperature" showUnit={false}/>],"SRAM / PSRAM","Min heap / watchdog","CRC errors / queue"]}/></Card>
      <Card title="PTZ Servo / YAS"><Metrics rows={[["PAN actual (°)",<TestReadout id="peripherals.ptz.pan.measured" showUnit={false}/>],"PAN target (°)",["TILT actual (°)",<TestReadout id="peripherals.ptz.tilt.measured" showUnit={false}/>],"TILT target (°)",["Servo link",<Unknown/>],["YAS service",<Unknown/>],"Volume / mute","Playback errors"]}/></Card>
    </div>
    <Card title="Lighting · applied setpoints">
      <LightingSchematic/>
      <div className="system-grid compact"><Metric label="PTZ MID"/><Metric label="PTZ FAR"/></div>
      <p className="muted compact">No applied settings or measured light data · Read-only</p>
    </Card>
  </>;
}
export function NetworkPanel() {
  const view=useLiveGroup(NETWORK_IDS);
  const {link,status,sessionState,control}=useDataRuntime();
  const [viewport,setViewport] = useState(() => window.innerWidth+" × "+window.innerHeight);
  useEffect(() => {
    const resize=()=>setViewport(window.innerWidth+" × "+window.innerHeight);
    window.addEventListener("resize",resize);
    return ()=>window.removeEventListener("resize",resize);
  },[]);
  const record=view.records["network.interfaces"];
  const observed=interfaces(record);
  const profile=networkProfile(view.records["network.profile"]);
  const wifi=observed.find(i=>i.wireless);
  const browser=navigator.platform || "Unknown";
  return <>
    <Source name="Robot network profile / interfaces · State stream" view={view}/>
    <div className={"system-grid"+(groupLabel(view)!=="LIVE · OS"?" stale-grid":"")}>
      <Card title="Robot · Wi-Fi"><Metrics rows={[["Network Profile",<strong className={"network-mode network-mode-"+profile.tone}>{profile.label}</strong>],["Adapter",fieldText(wifi?.name??dash,quality(record))],["OS link state",fieldText(wifi?.state?.toUpperCase()??dash,quality(record))],["IPv4",fieldText(wifi?.ipv4??dash,quality(record))]]}/></Card>
      <Card title="External · Application transport"><Metrics rows={[["Transport",window.location.protocol==="https:"?"WSS":"WS · loopback"],["State link",link.status],["State synchronization",status],["Session",sessionState.state],["State link attempts",link.attempts],["Link failure",link.failure??dash],["Telemetry request time","N/A · pushed State"],"Video / command latency",["Control lease",control.view?.state??"Unavailable"],["Control failure",control.failure??dash],["Control owner",control.view?.owner_role??"None / unavailable"],["Reserved role",control.view?.reserved_role??dash],["Reservation remaining",control.view?.reservation_seconds!=null?control.view.reservation_seconds+" s":dash]]}/></Card>
      <Card title="Internal · Robot interfaces"><Metrics rows={["DJI CAN","ESP32 UART","PTZ UART","Pi Zero 01 / 02","LiDAR Ethernet","YBMS"]}/>
        {observed.filter(i=>!i.wireless).map(i=><Metric key={i.name} label={"OS · "+i.name}>{fieldText((i.state?.toUpperCase()??dash)+" · "+(i.ipv4??dash),quality(record))}</Metric>)}
      </Card>
      <Card title="Operator Terminal"><Metrics rows={[["Browser-reported platform",browser],["HUD version","0.1.15-dev"],["Viewport",viewport+" CSS px"],["Touch points",navigator.maxTouchPoints],["Internet","Not required"],"Remote battery","SSID / band",["RSSI (dBm)",<TestReadout id="network.wifi.rssi" showUnit={false}/>],"Link quality","PHY link rate (Mbps)"]}/></Card>
    </div>
  </>;
}
