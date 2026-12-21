import { useEffect, useState } from "react";
import { cpuPercent, type ComputingSnapshot } from "../../services/computing";
import type { NetworkSnapshot } from "../../services/network";
import { Card, Metric, Metrics, Unknown, Source, dash, fmt, gib, elapsed, type StatusTab, type SampleView } from "./StatusWidgets";

export function OverviewPanel({ view, onTab }: { view: SampleView<ComputingSnapshot>; onTab: (tab: StatusTab) => void }) {
  const c = view.current;
  const cpu = cpuPercent(view.previous?.cpu_times.cpu, c?.cpu_times.cpu);
  const osStatus = view.stale ? c ? "STALE · OS" : "WAITING" : "LIVE · OS";
  const cards: { title: string; tab: StatusTab; detail: string; status?: string }[] = [
    { title:"Propulsion", tab:"Motion", detail:"4 motors · CAN" },
    { title:"Autonomous Power", tab:"Power", detail:"Makita A / B" },
    { title:"Computing", tab:"Computing", detail:fmt(cpu,0,"%") + " · " + fmt(c?.temperature_c,1," °C"), status:osStatus },
    { title:"Vision", tab:"Vision", detail:"CAM01–05" },
    { title:"Navigation", tab:"Navigation", detail:"LiDAR · IMU · Odometry" },
    { title:"Peripherals", tab:"Peripherals", detail:"ESP32 · PTZ · Lighting" },
    { title:"Network", tab:"Network", detail:"Development Web connection" },
    { title:"Storage", tab:"Computing", detail:gib(c?.system_storage?.free_bytes) + " free", status:osStatus },
    { title:"YAS Audio", tab:"Peripherals", detail:"Playback service" },
  ];
  return <>
    <div className="status-banner"><strong><Unknown>SSM STATUS UNKNOWN</Unknown></strong><span>Robot readiness and protection state not available</span></div>
    <div className="overview-grid">
      {cards.map(card => <button key={card.title} type="button" className="overview-card" onClick={() => onTab(card.tab)}>
        <strong>{card.title}</strong><span>{card.detail}</span><small className={card.status === "LIVE · OS" ? "source-live" : "muted"}>{card.status ?? "UNKNOWN"}</small>
      </button>)}
    </div>
    <Card title="Operation permissions">
      <div className="permission-grid">{["MANUAL","AUTO","INSPECT","PTZ","LIGHT","EXPORT"].map(label =>
        <div key={label}><strong>{label}</strong><Unknown/></div>)}</div>
      <p className="muted compact">Development preview · No operational permissions or control lease</p>
    </Card>
    <div className="system-source"><span>Control owner: {dash} · Uptime {elapsed(c?.uptime_seconds)}</span><strong className={view.stale ? "source-stale" : "source-live"}>{osStatus}</strong></div>
  </>;
}

function BatteryCard({ title, cells }: { title: string; cells?: boolean }) {
  return <Card title={title}>
    <div className="battery-readout"><div className="battery-outline"><span>{dash} %</span></div><Unknown/></div>
    <Metrics rows={["Voltage (V)","Current (A)","Power (W)","Temperature (°C)"]}/>
    {cells && <div className="cell-grid">{[1,2,3,4,5].map(i => <div key={i}><strong>{dash}</strong><small>C{i}</small></div>)}</div>}
    <Metric label={cells ? "Cell Δ / protection" : "Traction controller"}><Unknown/></Metric>
  </Card>;
}
export function PowerPanel() {
  return <>
    <div className="system-grid three-col"><BatteryCard title="Makita A" cells/><BatteryCard title="Makita B" cells/><BatteryCard title="DJI Traction"/></div>
    <div className="system-grid">
      <Card title="YPS / AUX"><Metrics rows={["VBAT (V)","Pi 5 / Peripherals / 12 V","Source current / power","Estimated runtime"]}/></Card>
      <Card title="YBMS Health"><Metrics rows={[["Diagnostic MCU",<Unknown/>],["A / B channels",<Unknown/>],["Hot-swap readiness",<Unknown/>],"Protection events"]}/></Card>
    </div>
  </>;
}
export function MotionPanel() {
  return <>
    <div className="status-banner"><strong>Wheel profile · <Unknown/></strong><button disabled type="button" title="Configuration service not integrated">Change profile</button></div>
    <div className="system-grid motion-grid">
      <Card title="Chassis">
        <div className="chassis-label">FRONT ↑</div>
        <div className="chassis-grid">
          {["FL","FR","RL","RR"].map(w => <div className={"wheel-card wheel-"+w} key={w}><strong>{w}</strong><Unknown/><small>{dash} RPM · {dash} A</small></div>)}
          <div className="chassis-centre">DJI MC<br/><Unknown/><small>CAN</small></div>
        </div>
      </Card>
      <div className="stack">
        <Card title="Kinematics"><Metrics rows={["Wheel diameter (mm)","Requested / actual speed (m/s)","Lateral speed (m/s)","Yaw rate (°/s)","Blade Station (m)","Start Offset (m)","Speed limit (m/s)",["Motion watchdog",<Unknown/>]]}/></Card>
        <Card title="CAN / Motion Controller"><Metrics rows={[["Link",<Unknown/>],"Bus errors / timeout","Feedback age (ms)",["Stop request",<Unknown/>],["Actual motion",<Unknown/>]]}/></Card>
      </div>
    </div>
  </>;
}
export function VisionPanel() {
  const cameras = [
    ["CAM01 · Inspection","Pi 5 / CSI"],["CAM02 · Inspection","Pi 5 / CSI"],
    ["CAM03 · Inspection","Pi Zero 1 / USB Ethernet"],["CAM04 · Inspection","Pi Zero 2 / USB Ethernet"],
  ];
  return <div className="system-grid">
    {cameras.map(([name,host]) => <Card title={name} key={name}>
      <Metrics rows={[["Design link",host],["Availability",<Unknown/>],"AF / capture","Last frame / save"]}/>
    </Card>)}
    <Card title="CAM05 · Course / PTZ">
      <div className="video-placeholder">NO VIDEO SOURCE</div>
      <Metrics rows={[["Design link","USB UVC"],"Live resolution","FPS / optical zoom","Focus","Capture / storage","Stream age (ms)"]}/>
    </Card>
    <Card title="Capture statistics"><Metrics rows={["Expected / accepted","Missing / failed","Remote spool","Last capture duration (ms)","Transfer / write",["Inspection state",<Unknown/>]]}/></Card>
  </div>;
}
export function NavigationPanel() {
  return <div className="system-grid">
    <Card title="Clearance (m)">
      <div className="clearance-grid"><span className="clearance-front">FRONT<br/>{dash}</span><span className="clearance-left">LEFT<br/>{dash}</span>
        <div className="clearance-body">YORIK</div><span className="clearance-right">RIGHT<br/>{dash}</span><span className="clearance-rear">REAR<br/>{dash}</span></div>
      <p className="muted compact">All directions unknown · No qualified clearance data</p>
    </Card>
    <Card title="Attitude · selected valid source">
      <div className="attitude-placeholder"><div className="attitude-ring"><span>?</span></div><strong>NO VALID ORIENTATION</strong></div>
      <Metrics rows={["Roll (°)","Pitch (°)","Yaw (°)"]}/>
    </Card>
    <Card title="Livox / IMU"><Metrics rows={[["LiDAR data",<Unknown/>],"Point rate (pts/s)","Data age (ms)","LiDAR IMU","DJI MC IMU","Processing latency (ms)"]}/></Card>
    <Card title="Localization / Navigation"><Metrics rows={["Distance / X (m)","Heading (°)",["Pose validity",<Unknown/>],["Navigation service",<Unknown/>],"Reference / uncertainty"]}/></Card>
  </div>;
}
export function PeripheralsPanel() {
  return <>
    <div className="system-grid">
      <Card title="ESP32-S3"><Metrics rows={[["UART / firmware",<Unknown/>],"Core 0 / 1 (%)","Chip temp (°C)","SRAM / PSRAM","Min heap / watchdog","CRC errors / queue"]}/></Card>
      <Card title="PTZ Servo / YAS"><Metrics rows={["PAN actual / target (°)","TILT actual / target (°)",["Servo link",<Unknown/>],["YAS service",<Unknown/>],"Volume / mute","Playback errors"]}/></Card>
    </div>
    <Card title="Lighting · applied setpoints">
      <div className="lighting-zones">{[1,2,3,4].map(z => <div className="zone-pair" key={z}>
        <div><strong>Z{z}</strong><small>{dash} % / {dash} K</small></div>
        <span>Pair {z}/{z+4}</span>
        <div><strong>Z{z+4}</strong><small>{dash} % / {dash} K</small></div>
      </div>)}</div>
      <div className="system-grid compact"><Metric label="PTZ MID"/><Metric label="PTZ FAR"/></div>
      <p className="muted compact">No applied settings or measured light data · Read-only</p>
    </Card>
  </>;
}
export function NetworkPanel({ view }: { view: SampleView<NetworkSnapshot> }) {
  const [viewport,setViewport] = useState(() => window.innerWidth+" × "+window.innerHeight);
  useEffect(() => {
    const resize=()=>setViewport(window.innerWidth+" × "+window.innerHeight);
    window.addEventListener("resize",resize);
    return ()=>window.removeEventListener("resize",resize);
  },[]);
  const current=view.current;
  const wifi=current?.interfaces.find(i=>i.wireless);
  const browser=navigator.platform || "Unknown";
  return <>
    <Source name="Linux network interfaces · HTTP preview" view={view}/>
    <div className={"system-grid"+(view.stale?" stale-grid":"")}>
      <Card title="Wireless"><Metrics rows={[["Adapter",wifi?.name],["OS link state",wifi?.state?.toUpperCase()],["IPv4",wifi?.ipv4],"SSID / band","RSSI / quality","PHY link rate (Mbps)"]}/></Card>
      <Card title="Application connection"><Metrics rows={[["HTTP request time",fmt(current?.http_ms,0," ms")],["Transport",window.location.protocol.toUpperCase().replace(":","")],"WebSocket / heartbeat","Video / command latency",["Control lease",<Unknown/>],["Control owner",<Unknown/>]]}/></Card>
      <Card title="Internal interfaces"><Metrics rows={["DJI CAN","ESP32 UART","PTZ UART","Pi Zero 01 / 02","LiDAR Ethernet","YBMS"]}/>
        {current?.interfaces.filter(i=>!i.wireless).map(i=><Metric key={i.name} label={"OS · "+i.name}>{i.state?.toUpperCase() ?? dash} · {i.ipv4 ?? dash}</Metric>)}
      </Card>
      <Card title="Operator Terminal"><Metrics rows={[["Browser-reported platform",browser],["HUD version","0.0.7-dev"],["Viewport",viewport+" CSS px"],["Touch points",navigator.maxTouchPoints],["Internet","Not required"],"Tablet battery","Reconnect count"]}/></Card>
    </div>
  </>;
}
export function EventsPanel() {
  return <Card title="Application events">
    <div className="event-filters">{["All","Critical","Warning","Notice","Active only","Export log"].map(label=><button type="button" disabled key={label} title="Event source not integrated">{label}</button>)}</div>
    <div className="empty-status"><Unknown>EVENT SOURCE UNAVAILABLE</Unknown><p>Application Logger not integrated. No event or fault-free status can be confirmed.</p></div>
  </Card>;
}
