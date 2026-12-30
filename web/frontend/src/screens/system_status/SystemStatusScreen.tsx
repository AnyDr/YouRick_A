import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { tabs, type StatusTab } from "./StatusWidgets";
import { useDataRuntime } from "../../store/DataRuntimeProvider";
import { StatusTray } from "../../components/navigation/StatusTray";
import { WorkingMenu } from "../main_hud/MainHUD";
import { ComputingScreen } from "./ComputingScreen";
import { OverviewPanel, PowerPanel, MotionPanel, VisionPanel, NavigationPanel, PeripheralsPanel, NetworkPanel } from "./StatusPanels";
import { EventsPanel } from "./EventsPanel";
import type { EventSeverity, EventSeverityFilter } from "./livePresentation";

export function SystemStatusScreen({ tab, onTab, activeEvents,onActiveEvents,severity,onSeverity,query,onQuery,eventSource,onEventSource,eventPeriod,onEventPeriod,positions,onSetup,onMain,onLighting,onStartup,onLogout,onArchive,onSettings,wheelPickerRequested,onWheelPickerConsumed,onDeveloper,onBack }: {
  onDeveloper:()=>void;onBack:()=>void;
  onSettings:()=>void;wheelPickerRequested:boolean;onWheelPickerConsumed:()=>void;
  onArchive:()=>void;
  tab: StatusTab; onTab: (tab: StatusTab) => void; activeEvents:boolean;onActiveEvents:(v:boolean)=>void;severity:readonly EventSeverity[];onSeverity:(v:EventSeverityFilter)=>void;query:string;onQuery:(v:string)=>void;positions:Partial<Record<StatusTab,number>>;
  eventSource:string;onEventSource:(v:string)=>void;eventPeriod:string;onEventPeriod:(v:string)=>void;
  onSetup?:()=>void;onMain:()=>void;onLighting:()=>void;onStartup:()=>void;onLogout?:()=>void;
}) {
  const [menu,setMenu]=useState(false);
  const {sessionState}=useDataRuntime();
  const observer=sessionState.role==="OBSERVER";
  const allowedTabs:readonly StatusTab[]=observer?["Computing","Vision","Network"]:tabs;
  useEffect(()=>{if(wheelPickerRequested)onWheelPickerConsumed();},[wheelPickerRequested,onWheelPickerConsumed]);
  const content=useRef<HTMLDivElement>(null);
  function choose(next:StatusTab, fromTray=false) {
    if(!allowedTabs.includes(next))return;
    if(content.current)positions[tab]=content.current.scrollTop;
    if(next==="Events"&&fromTray)onActiveEvents(true);
    onTab(next);
  }
  useLayoutEffect(()=>{if(content.current)content.current.scrollTop=positions[tab]??0;},[tab,positions]);
  return <main className="system-screen working-screen">
    <StatusTray onStatus={t=>choose(t,true)} onMenu={()=>setMenu(true)}/>
    <header className="system-top status-heading archive-header"><h1>System Status</h1><button type="button" className="lighting-back" onClick={onBack}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19 12H5m7-7-7 7 7 7"/></svg>Back</button></header>
    <nav className="system-tabs" aria-label="System Status tabs">{allowedTabs.map(t => <button key={t} type="button" onClick={()=>choose(t)} aria-current={t===tab?"page":undefined}>{t}</button>)}</nav>
    <div className="status-scroll" ref={content} onScroll={e=>{positions[tab]=e.currentTarget.scrollTop;}}><div className="status-content" key={tab}>
      {!observer&&tab==="Overview" && <OverviewPanel onTab={choose}/>}
      {!observer&&tab==="Power" && <PowerPanel/>}
      {tab==="Computing" && <ComputingScreen/>}
      {!observer&&tab==="Motion" && <MotionPanel initialPicker={wheelPickerRequested}/>}
      {tab==="Vision" && <VisionPanel/>}
      {!observer&&tab==="Navigation" && <NavigationPanel/>}
      {!observer&&tab==="Peripherals" && <PeripheralsPanel/>}
      {tab==="Network" && <NetworkPanel/>}
      {!observer&&tab==="Events" && <EventsPanel activeOnly={activeEvents} onActiveOnly={onActiveEvents} severity={severity} onSeverity={onSeverity} query={query} onQuery={onQuery} source={eventSource} onSource={onEventSource} period={eventPeriod} onPeriod={onEventPeriod}/>}
    </div></div>
    {menu&&<WorkingMenu current="status" onDeveloper={()=>{setMenu(false);onDeveloper();}} onSettings={()=>{setMenu(false);onSettings();}} onArchive={()=>{setMenu(false);onArchive();}} onClose={()=>setMenu(false)} onMain={onMain} onSetup={onSetup} onLighting={onLighting} onStatus={()=>{choose(observer?"Computing":"Overview");setMenu(false);}} onStartup={onStartup} onLogout={onLogout}/>}
  </main>;
}
