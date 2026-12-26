import { useEffect, useState } from "react";
import { LightingSchematic } from "../lighting_control/LightingControl";
import { useDataRuntime, useLiveGroup } from "../../store/DataRuntimeProvider";
import { TestReadout } from "../../components/indicators/TestReadout";
import { COMPUTING_IDS, STORAGE_IDS, NETWORK_IDS, liveNumber, quality, fieldText, groupLabel, interfaces, networkProfile, SAFETY_IDS, safetyPresentation } from "./livePresentation";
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
  const {control}=useDataRuntime();
  const computing=useLiveGroup("computing",COMPUTING_IDS,1000);
  const storage=useLiveGroup("storage",STORAGE_IDS,5000);
  const safety=useLiveGroup("computing",SAFETY_IDS,1000);
  const sys=safetyPresentation(safety.records[SAFETY_IDS[0]],safety.status==="READY");
  const c=computing.records,s=storage.records;
  const cpu=c["system.cpu.utilization"],temp=c["system.cpu.temperature"],free=s["system.storage.free"];
  const osStatus=groupLabel(computing);
  const cards: { title: string; tab: StatusTab; detail: string; status?: string }[] = [
    { title:"Propulsion", tab:"Motion", detail:"4 motors · CAN" },
    { title:"Autonomous Power", tab:"Power", detail:"Makita A / B" },
    { title:"Computing", tab:"Computing", detail:fieldText(fmt(liveNumber(cpu),0,"%"),quality(cpu)) + " · " + fieldText(fmt(liveNumber(temp),1," °C"),quality(temp)), status:osStatus },
    { title:"Vision", tab:"Vision", detail:"CAM01–05" },
    { title:"Navigation", tab:"Navigation", detail:"LiDAR · IMU · Odometry" },
    { title:"Peripherals", tab:"Peripherals", detail:"ESP32 · PTZ · Lighting" },
    { title:"Network", tab:"Network", detail:"Development Web connection" },
    { title:"Storage", tab:"Computing", detail:fieldText(gib(liveNumber(free))+" available",quality(free)), status:groupLabel(storage) },
    { title:"YAS Audio", tab:"Peripherals", detail:"Playback service" },
  ];
  return <>
    <div className="status-banner"><strong><Unknown>SSM STATUS {sys.label}</Unknown></strong><span>{sys.detail}</span></div>
    <div className="overview-grid">
      {cards.map(card => <button key={card.title} type="button" className="overview-card" onClick={() => onTab(card.tab)}>
        <DiagnosticIcon name={card.title}/><div><strong>{card.title}</strong><span>{card.detail}</span></div><small className={card.status === "LIVE · OS" ? "source-live" : "muted"}>{card.status ?? "UNKNOWN"}</small>
      </button>)}
    </div>
    <Card title="Operation permissions">
      <div className="permission-grid">{["MANUAL","AUTO","INSPECT","PTZ","LIGHT","EXPORT"].map(label =>
        <div key={label}><strong>{label}</strong>{sys.denied&&label!=="EXPORT"?<span>NOT QUALIFIED</span>:<Unknown/>}</div>)}</div>
      <p className="muted compact">Development preview · No physical command dispatch</p>
    </Card>
    <div className="system-source"><span>Control owner: {control.view?.owner_role??dash} · E-STOP: UNKNOWN · Uptime {fieldText(elapsed(liveNumber(c["system.uptime"])),quality(c["system.uptime"]))}</span><strong className={osStatus==="LIVE · OS"?"source-live":"source-stale"}>{osStatus}</strong></div>
  </>;
}

function BatteryCard({ title, battery, cells }: { title: string; battery:"a"|"b"|"dji"; cells?: boolean }) {
  return <Card title={title}>
    <div className="battery-readout"><div className="battery-outline"><span><TestReadout id={`power.battery.${battery}.soc`}/></span></div><Unknown/></div>
    <Metrics rows={battery==="dji"?["Voltage (V)","Current (A)","Power (W)","Temperature (°C)"]:[
      ["Voltage (V)",<TestReadout id={`power.battery.${battery}.voltage`} showUnit={false}/>],
      ["Current (A)",<TestReadout id={`power.battery.${battery}.current`} showUnit={false}/>],
      "Power (W)",["Temperature (°C)",<TestReadout id={`power.battery.${battery}.temperature`} showUnit={false}/>]
    ]}/>
    {cells && <div className="cell-grid">{[1,2,3,4,5].map(i => <div key={i}><strong>{dash}</strong><small>C{i}</small></div>)}</div>}
    <Metric label={cells ? "Cell Δ / protection" : "Traction controller"}><Unknown/></Metric>
  </Card>;
}
export function PowerPanel() {
  return <>
    <section className="power-domain"><h2>Autonomous power · AUX</h2><div className="system-grid"><BatteryCard title="Makita A" battery="a" cells/><BatteryCard title="Makita B" battery="b" cells/></div>
      <div className="system-grid"><Card title="YPS / AUX"><Metrics rows={["VBAT (V)","Pi 5 / Peripherals / 12 V","Source current / power","Estimated runtime"]}/></Card>
      <Card title="YBMS Health"><Metrics rows={[["Diagnostic MCU",<Unknown/>],["A / B channels",<Unknown/>],["Hot-swap readiness",<Unknown/>],"Protection events"]}/></Card></div>
    </section>
    <div className="system-grid">
      <section className="power-domain"><h2>Traction power</h2><BatteryCard title="DJI" battery="dji"/></section>
      <section className="power-domain"><h2>Operator Terminal</h2><Card title="Remote · independent battery">
        <div className="battery-readout"><div className="battery-outline"><span>— %</span></div><Unknown/></div>
        <Metric label="Charge state">—</Metric><p className="muted compact">Battery data not available from terminal.</p>
      </Card></section>
    </div>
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
  const [picker,setPicker]=useState(initialPicker);
  const [candidate,setCandidate]=useState<string|null>(null);
  return <>
    <div className="status-banner"><strong>Wheel profile · <Unknown/></strong><button type="button" onClick={()=>{setCandidate(null);setPicker(true);}}>View profiles</button></div>
    <div className="system-grid motion-grid">
      <Card title="Chassis">
        <div className="chassis-label">FRONT ↑</div>
        <div className="chassis-grid">
          {["FL","FR","RL","RR"].map(w => <div className={"wheel-card wheel-"+w} key={w}><svg className="wheel-glyph" viewBox="0 0 64 64" aria-hidden="true"><rect x="17" y="6" width="30" height="52" rx="9" stroke="#64748b" strokeWidth="2" fill="none" strokeDasharray="4 3"/></svg><strong>{w}</strong><Unknown/><small>{dash} RPM · {dash} A</small></div>)}
          <div className="chassis-centre">DJI MC<br/><Unknown/><small>CAN</small></div>
        </div>
      </Card>
      <div className="stack">
        <Card title="Kinematics"><Metrics rows={["Wheel diameter (mm)","Requested speed (m/s)",["Actual longitudinal speed (m/s)",<TestReadout id="motion.velocity.x.measured" showUnit={false}/>],["Lateral speed (m/s)",<TestReadout id="motion.velocity.y.measured" showUnit={false}/>],["Yaw rate (°/s)",<TestReadout id="motion.yaw_rate.measured" showUnit={false}/>],["Blade Station (m)",<TestReadout id="motion.blade_station" showUnit={false}/>],"Start Offset (m)","Speed limit (m/s)",["Motion watchdog",<Unknown/>]]}/></Card>
        <Card title="CAN / Motion Controller"><Metrics rows={[["Link",<Unknown/>],"Bus errors / timeout","Feedback age (ms)",["Stop request",<Unknown/>],["Actual motion",<Unknown/>]]}/></Card>
      </div>
    </div>
    {picker&&<div className="overlay" onClick={()=>setPicker(false)}><section className="dialog wheel-picker" role="dialog" aria-modal="true" aria-label="Wheel profile preview" onClick={e=>e.stopPropagation()}>
      <h2>Wheel Profile · TEST</h2><p className="muted">Current applied profile unknown. Illustrative wheel types.</p>
      <div className="wheel-options">{wheelProfiles.map(w=><button type="button" key={w.name} aria-pressed={candidate===w.name} onClick={()=>setCandidate(w.name)}>
        <WheelGlyph mecanum={w.type==="Mecanum"}/><div><strong>{w.name}</strong><small>{w.type} · {w.type==="Mecanum"?"Forward / Turn / Slide":"Forward / Turn"}</small></div>
      </button>)}</div>
      <p className="muted">Applying requires confirmed stationary chassis, inactive program and authorized configuration service.</p>
      <div className="actions"><button type="button" onClick={()=>setPicker(false)}>Close</button><button type="button" disabled>Apply profile</button></div>
    </section></div>}
  </>;
}
export function VisionPanel() {
  const cameras = [
    ["CAM01 · Inspection","Pi 5 / CSI"],["CAM02 · Inspection","Pi 5 / CSI"],
    ["CAM03 · Inspection","Pi Zero 1 / USB Ethernet"],["CAM04 · Inspection","Pi Zero 2 / USB Ethernet"],
  ];
  return <><Card title="Camera topology"><div className="vision-topology">
    <div className="vision-course"><DiagnosticIcon name="Vision"/><strong>CAM05</strong><small>Course / PTZ · UNKNOWN</small></div>
    <div className="vision-inspection">{cameras.map(([name])=><div key={name}><DiagnosticIcon name="Vision"/><strong>{name.split(" · ")[0]}</strong><small>UNKNOWN</small></div>)}</div>
  </div></Card><div className="system-grid">
    {cameras.map(([name,host]) => <Card title={name} key={name}>
      <Metrics rows={[["Design link",host],["Availability",<Unknown/>],"AF / capture","Last frame / save"]}/>
    </Card>)}
    <Card title="CAM05 · Course / PTZ">
      <div className="video-placeholder">NO VIDEO SOURCE</div>
      <Metrics rows={[["Design link","USB UVC"],"Live resolution","FPS / optical zoom","Focus","Capture / storage","Stream age (ms)"]}/>
    </Card>
    <Card title="Capture statistics"><Metrics rows={["Expected / accepted","Missing / failed","Remote spool","Last capture duration (ms)","Transfer / write",["Inspection state",<Unknown/>]]}/></Card>
  </div></>;
}
export function NavigationPanel() {
  return <div className="system-grid">
    <Card title="Clearance (m)">
      <div className="clearance-grid"><span className="clearance-front">FRONT<br/><TestReadout id="navigation.clearance.front" showUnit={false}/></span><span className="clearance-left">LEFT<br/><TestReadout id="navigation.clearance.left" showUnit={false}/></span>
        <div className="clearance-body">YORIK</div><span className="clearance-right">RIGHT<br/><TestReadout id="navigation.clearance.right" showUnit={false}/></span><span className="clearance-rear">REAR<br/><TestReadout id="navigation.clearance.rear" showUnit={false}/></span></div>
      <p className="muted compact">Actual clearance unknown · No qualified clearance data</p>
    </Card>
    <Card title="Attitude · selected valid source">
      <div className="attitude-placeholder"><div className="attitude-ring"><svg viewBox="0 0 100 100" aria-hidden="true"><circle cx="50" cy="50" r="44"/><path d="M50 8v9M50 83v9M8 50h9M83 50h9M25 25l5 5M75 25l-5 5M25 75l5-5M75 75l-5-5"/><path d="M30 50h13l7 7 7-7h13" strokeDasharray="3 4"/></svg><span>?</span></div><strong>NO VALID ORIENTATION</strong></div>
      <Metrics rows={[["Roll (°)",<TestReadout id="navigation.attitude.roll" showUnit={false}/>],["Pitch (°)",<TestReadout id="navigation.attitude.pitch" showUnit={false}/>],["Yaw (°)",<TestReadout id="navigation.attitude.yaw" showUnit={false}/>]]}/>
    </Card>
    <Card title="Livox / IMU"><Metrics rows={[["LiDAR data",<Unknown/>],"Point rate (pts/s)","Data age (ms)","LiDAR IMU","DJI MC IMU","Processing latency (ms)"]}/></Card>
    <Card title="Localization / Navigation"><Metrics rows={["Distance / X (m)","Heading (°)",["Pose validity",<Unknown/>],["Navigation service",<Unknown/>],"Reference / uncertainty"]}/></Card>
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
  const view=useLiveGroup("network",NETWORK_IDS,1000);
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
export function EventsPanel({activeOnly,onActiveOnly,severity,onSeverity,query,onQuery}:{activeOnly:boolean;onActiveOnly:(v:boolean)=>void;severity:string;onSeverity:(v:string)=>void;query:string;onQuery:(v:string)=>void}) {
  return <Card title="Application events">
    <div className="event-filters">{["All","Critical","Warning","Notice"].map(label=><button type="button" key={label} aria-pressed={severity===label} onClick={()=>onSeverity(label)}>{label}</button>)}
      <button type="button" aria-pressed={activeOnly} onClick={()=>onActiveOnly(!activeOnly)}>Active only</button>
    </div>
    <div className="event-search"><input type="search" aria-label="Filter events" placeholder="Search event ID / source / text" value={query} onChange={e=>onQuery(e.target.value)}/><button type="button" disabled title="Application Logger not integrated">Export log</button></div>
    <div className="event-header"><span>Time / severity</span><span>Source / event</span><span>State</span></div>
    <div className="empty-status"><Unknown>EVENT SOURCE UNAVAILABLE</Unknown><p>Application Logger not integrated. No event or fault-free status can be confirmed.</p></div>
  </Card>;
}
