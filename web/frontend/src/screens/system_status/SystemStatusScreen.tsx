import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { readComputing } from "../../services/computing";
import { readNetwork } from "../../services/network";
import { tabs, type StatusTab, usePreviewSample } from "./StatusWidgets";
import { StatusTray } from "../../components/navigation/StatusTray";
import { WorkingMenu } from "../main_hud/MainHUD";
import { ComputingScreen } from "./ComputingScreen";
import { OverviewPanel, PowerPanel, MotionPanel, VisionPanel, NavigationPanel, PeripheralsPanel, NetworkPanel, EventsPanel } from "./StatusPanels";

export function SystemStatusScreen({ tab, onTab, activeEvents,onActiveEvents,severity,onSeverity,query,onQuery,positions,onSetup,onMain,onLighting,onStartup,onLogout,onArchive,onSettings,wheelPickerRequested,onWheelPickerConsumed,onDeveloper,onBack }: {
  onDeveloper:()=>void;onBack:()=>void;
  onSettings:()=>void;wheelPickerRequested:boolean;onWheelPickerConsumed:()=>void;
  onArchive:()=>void;
  tab: StatusTab; onTab: (tab: StatusTab) => void; activeEvents:boolean;onActiveEvents:(v:boolean)=>void;severity:string;onSeverity:(v:string)=>void;query:string;onQuery:(v:string)=>void;positions:Partial<Record<StatusTab,number>>;
  onSetup?:()=>void;onMain:()=>void;onLighting:()=>void;onStartup:()=>void;onLogout?:()=>void;
}) {
  const [menu,setMenu]=useState(false);
  useEffect(()=>{if(wheelPickerRequested)onWheelPickerConsumed();},[wheelPickerRequested,onWheelPickerConsumed]);
  const content=useRef<HTMLDivElement>(null);
  const computing = usePreviewSample(tab === "Overview" || tab === "Computing", readComputing);
  const network = usePreviewSample(tab === "Network", readNetwork);
  function choose(next:StatusTab, fromTray=false) {
    if(content.current)positions[tab]=content.current.scrollTop;
    if(next==="Events"&&fromTray)onActiveEvents(true);
    onTab(next);
  }
  useLayoutEffect(()=>{if(content.current)content.current.scrollTop=positions[tab]??0;},[tab,positions]);
  return <main className="system-screen working-screen">
    <StatusTray onStatus={t=>choose(t,true)} onMenu={()=>setMenu(true)}/>
    <header className="system-top status-heading archive-header"><h1>System Status</h1><button type="button" className="lighting-back" onClick={onBack}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19 12H5m7-7-7 7 7 7"/></svg>Back</button></header>
    <nav className="system-tabs" aria-label="System Status tabs">{tabs.map(t => <button key={t} type="button" onClick={()=>choose(t)} aria-current={t===tab?"page":undefined}>{t}</button>)}</nav>
    <div className="status-scroll" ref={content} onScroll={e=>{positions[tab]=e.currentTarget.scrollTop;}}><div className="status-content" key={tab}>
      {tab==="Overview" && <OverviewPanel view={computing} onTab={choose}/>}
      {tab==="Power" && <PowerPanel/>}
      {tab==="Computing" && <ComputingScreen view={computing}/>}
      {tab==="Motion" && <MotionPanel initialPicker={wheelPickerRequested}/>}
      {tab==="Vision" && <VisionPanel/>}
      {tab==="Navigation" && <NavigationPanel/>}
      {tab==="Peripherals" && <PeripheralsPanel/>}
      {tab==="Network" && <NetworkPanel view={network}/>}
      {tab==="Events" && <EventsPanel activeOnly={activeEvents} onActiveOnly={onActiveEvents} severity={severity} onSeverity={onSeverity} query={query} onQuery={onQuery}/>}
    </div></div>
    <footer className="system-footer"><span>YORIK-A · HUD-05 · 0.1.11-dev</span><span>Read-only preview · No robot control</span></footer>
    {menu&&<WorkingMenu current="status" onDeveloper={()=>{setMenu(false);onDeveloper();}} onSettings={()=>{setMenu(false);onSettings();}} onArchive={()=>{setMenu(false);onArchive();}} onClose={()=>setMenu(false)} onMain={onMain} onSetup={onSetup} onLighting={onLighting} onStatus={()=>{choose("Overview");setMenu(false);}} onStartup={onStartup} onLogout={onLogout}/>}
  </main>;
}
