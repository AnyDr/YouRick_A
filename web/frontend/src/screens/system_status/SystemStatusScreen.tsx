import { readComputing } from "../../services/computing";
import { readNetwork } from "../../services/network";
import { tabs, type StatusTab, usePreviewSample, Unknown } from "./StatusWidgets";
import { ComputingScreen } from "./ComputingScreen";
import { OverviewPanel, PowerPanel, MotionPanel, VisionPanel, NavigationPanel, PeripheralsPanel, NetworkPanel, EventsPanel } from "./StatusPanels";

export function SystemStatusScreen({ tab, onTab, onBack, onLogout }: {
  tab: StatusTab; onTab: (tab: StatusTab) => void; onBack: () => void; onLogout?: () => void;
}) {
  const computing = usePreviewSample(tab === "Overview" || tab === "Computing", readComputing);
  const network = usePreviewSample(tab === "Network", readNetwork);
  return <main className="system-screen">
    <div className="status-tray" aria-label="Development status tray">
      <button onClick={()=>onTab("Network")} type="button"><small>LINK</small><span>— %</span></button>
      {["DJI","A","B"].map(x=><button key={x} onClick={()=>onTab("Power")} type="button"><small>{x}</small><span>— %</span></button>)}
      <button className="tray-sys" onClick={()=>onTab("Events")} type="button"><small>SYS</small><Unknown/></button>
      <button onClick={()=>onTab("Computing")} type="button"><small>MEM</small><span>—</span></button>
      <button onClick={()=>onTab("Vision")} type="button"><small>CAM</small><span>— / 5</span></button>
    </div>
    <header className="system-top">
      <button onClick={onBack} type="button" aria-label="Return to startup">‹ Back</button>
      <h1>System Status</h1><span className="preview-tag">DEVELOPMENT</span>
      {onLogout && <button type="button" onClick={onLogout}>Logout</button>}
    </header>
    <nav className="system-tabs" aria-label="System Status tabs">{tabs.map(t => <button key={t} type="button" onClick={()=>onTab(t)} aria-current={t===tab?"page":undefined}>{t}</button>)}</nav>
    <div className="status-content" key={tab}>
      {tab==="Overview" && <OverviewPanel view={computing} onTab={onTab}/>}
      {tab==="Power" && <PowerPanel/>}
      {tab==="Computing" && <ComputingScreen view={computing}/>}
      {tab==="Motion" && <MotionPanel/>}
      {tab==="Vision" && <VisionPanel/>}
      {tab==="Navigation" && <NavigationPanel/>}
      {tab==="Peripherals" && <PeripheralsPanel/>}
      {tab==="Network" && <NetworkPanel view={network}/>}
      {tab==="Events" && <EventsPanel/>}
    </div>
    <footer className="system-footer"><span>YORIK-A · HUD-05 · 0.0.3-dev</span><span>Read-only preview · No robot control</span></footer>
  </main>;
}
