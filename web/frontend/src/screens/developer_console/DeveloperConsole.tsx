import {useLayoutEffect,useRef,useState,type ReactNode} from "react";
import {HoldButton} from "../../components/controls/PreviewControls";
import {StatusTray} from "../../components/navigation/StatusTray";
import {MissionBar,WorkingMenu,type TestMission} from "../main_hud/MainHUD";
import {useLiveGroup,useDataRuntime} from "../../store/DataRuntimeProvider";
import {useRegistry} from "../../store/WebStateProvider";
import {COMPUTING_IDS,webSessionLabel} from "../system_status/livePresentation";
import {Metric,Source,Unknown,type StatusTab} from "../system_status/StatusWidgets";
import {NetworkProfilePanel} from "./NetworkProfilePanel";
import {ServiceMonitor} from "../system_status/ComputingScreen";
const tabs=["Control","Services","Configuration","System"] as const;
export type DeveloperTab=typeof tabs[number];
type Props={tab:DeveloperTab;onTab:(t:DeveloperTab)=>void;mission:TestMission;onMission:(m:TestMission)=>void;onBack:()=>void;onSetup?:()=>void;
  onMain:()=>void;onLighting:()=>void;onStatus:(t:StatusTab)=>void;onArchive:()=>void;onSettings:()=>void;onStartup:()=>void;onLogout?:()=>void};

function Panel({title,children,className=""}:{title:string;children:ReactNode;className?:string}) {
  return <section className={"system-card settings-panel "+className}><h2>{title}</h2>{children}</section>;
}
// Reference candidates from approved D02.B.05/07/10, not registered limits.
const candidates=[
  {name:"Detailed inspection speed",value:"50",unit:"% Max Speed",scope:"Operational"},
  {name:"Drive dead zone",value:"4",unit:"px @ 40 px",scope:"Terminal"},
  {name:"Turn dead zone",value:"6",unit:"px @ 40 px",scope:"Terminal"},
  {name:"Slide dead zone",value:"5",unit:"px",scope:"Terminal"},
  {name:"Slide Expo",value:"50",unit:"%",scope:"Terminal"},
  {name:"Max Slide Speed",value:"50",unit:"% Max Speed",scope:"Wheel"},
  {name:"PTZ dead zone",value:"10",unit:"%",scope:"Terminal"},
  {name:"PTZ Expo",value:"60",unit:"%",scope:"Terminal"}
] as const;
export function DeveloperConsole({tab,onTab,mission,onMission,onBack,onSetup,onMain,onLighting,onStatus,onArchive,onSettings,onStartup,onLogout}:Props) {
  const [menu,setMenu]=useState(false);
  const [audioOpen,setAudioOpen]=useState(false);
  const content=useRef<HTMLDivElement>(null);
  const positions=useRef<Partial<Record<DeveloperTab,number>>>({});
  const computing=useLiveGroup("computing",COMPUTING_IDS,1000,tab==="Services");
  const registry=useRegistry(),{status:dataStatus,sessionState,control,takeControl,releaseControl}=useDataRuntime();
  const lease=control.view;
  const action=control.action;
  const actionPending=action?.phase==="pending";
  const fixtureCount=dataStatus==="READY"&&registry?Object.values(registry.assignments).filter(source=>source==="TEST").length:null;
  const running=mission.program==="RUN";
  useLayoutEffect(()=>{if(content.current)content.current.scrollTop=positions.current[tab]??0;},[tab]);
  function chooseTab(next:DeveloperTab){if(content.current)positions.current[tab]=content.current.scrollTop;onTab(next);}
  return <main className={"working-screen archive-screen settings-screen developer-screen"+(running&&audioOpen?" audio-running":"")}>
    <StatusTray onMenu={()=>setMenu(true)} onStatus={onStatus} onAudioOpenChange={setAudioOpen}/>
    <header className="archive-header"><h1>Developer Console</h1><button type="button" className="lighting-back" onClick={onBack}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19 12H5m7-7-7 7 7 7"/></svg>Back</button></header>
    <nav className="system-tabs archive-tabs" aria-label="Developer Console tabs">{tabs.map(t=><button type="button" key={t} aria-current={tab===t?"page":undefined} onClick={()=>chooseTab(t)}>{t}</button>)}</nav>
    {running&&<div className={"archive-run"+(audioOpen?" audio-open":"")}><MissionBar mission={mission} onChange={onMission} blocked allowPause compact/><span>TEST program only · no physical control.</span></div>}
    <div className="archive-scroll developer-scroll" ref={content} onScroll={e=>{positions.current[tab]=e.currentTarget.scrollTop;}}>
      <div className="developer-banner"><span><strong>TEST PREVIEW</strong> · Developer authorized</span><span>{lease?.owned?"Control Lease held":lease?.owner_role?"Control held by "+lease.owner_role:"No Control Lease"}</span></div>
      {tab==="Control"&&<div className="settings-grid">
        <Panel title="Control Authority">
          <Metric label="Access level">Developer</Metric><Metric label="Developer authorization">Confirmed</Metric>
          <Metric label="Control owner">{lease?.owner_role??"None / unavailable"}</Metric><Metric label="Control lease">{lease?.state??"Unavailable"}{lease?.link_warning?" · link warning":""}</Metric>
          <Metric label="Actual motion state"><Unknown/></Metric><Metric label="Mission state"><span className="developer-test">{mission.program} · TEST</span></Metric>
          <Metric label="System protection">{lease?lease.protection_active?"BLOCKED":"Not latched · Preview":<Unknown/>}</Metric>
        </Panel>
        <Panel title="Control Actions">
          <div className="developer-actions">
            <HoldButton key={"take-"+lease?.generation} label="TAKE CONTROL" hint="Hold 0.8 s to take control" className="developer-control-button take-control" progress="fill" duration={800} disabled={actionPending||!lease||lease.owned||lease.protection_active||lease.state==="TRANSFER_PENDING"||lease.state==="RESERVED"} onComplete={()=>takeControl()}/>
            <HoldButton key={"release-"+lease?.generation} label="RELEASE CONTROL" hint="Hold 0.8 s to release control" className="developer-control-button release-control" progress="fill" duration={800} disabled={actionPending||!lease?.owned} onComplete={()=>releaseControl()}/>
          </div>
          <p className="control-action-result" role="status">{action?("Last request: "+(action.kind==="take"?"Take":"Release")+" control · "+action.phase):"Hold for 0.8 s"}</p>
          <p className="settings-note">Logical Preview ownership only; physical motion state remains unknown. No motion dispatch.</p>
        </Panel>
        <Panel title="Connected Terminals" className="settings-span">
          <div className="developer-terminal"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="14" rx="2"/><path d="M8 21h8M12 18v3"/></svg><div><strong>Current browser</strong><small>Developer session · {lease?.owned?"Control Lease held":"no assigned Control Lease"}</small></div><span className="developer-test">TEST</span></div>
          <Metric label="Other terminals / roles">Unavailable</Metric>
        </Panel>
      </div>}
      {tab==="Services"&&<div className="settings-stack">
        <Source name="Existing computing source" view={computing}/>
        <ServiceMonitor view={computing}/>
        <Panel title="Registered Service Actions">
          <div className="developer-service"><div><strong>Web Backend</strong><small>Session endpoint</small></div><span>{webSessionLabel(sessionState)}</span><button type="button" disabled>Restart</button></div>
          <Metric label="Startup / Health / Restart count">Unavailable</Metric>
          <p className="settings-note">No registered safe restart operations. Core maintenance remains protected; no arbitrary process controls.</p>
          <button type="button" onClick={()=>onStatus("Computing")}>Open Computing Diagnostics</button>
        </Panel>
      </div>}
      {tab==="Configuration"&&<div className="settings-stack">
        <NetworkProfilePanel/>
        <Panel title="Configuration Registry">
          <Metric label="Registry / Actual revision">Unavailable</Metric><Metric label="Apply class">Not registered</Metric>
          <div className="developer-parameter-wrap"><table className="developer-parameters"><thead><tr><th>Parameter</th><th>Scope</th><th>Actual</th><th>Reference draft</th><th>Unit / range</th></tr></thead><tbody>
            {candidates.map(p=><tr key={p.name}><th>{p.name}</th><td>{p.scope}</td><td>—</td><td><input aria-label={p.name+" reference"} value={p.value} disabled readOnly/></td><td>{p.unit}<small>Range unknown</small></td></tr>)}
          </tbody></table></div>
          <p className="settings-note">Reference candidates only. Actual registered parameters, permitted limits and revisions are not available.</p>
          <div className="settings-actions developer-config-actions"><button type="button" disabled>Discard</button><button type="button" disabled>Apply</button></div>
        </Panel>
        <Panel title="TEST Data"><Metric label="Source">Backend static fixture · TEST</Metric><Metric label="Fixture data">{fixtureCount===null?"Unavailable":fixtureCount+" records · TEST"}</Metric><small className="settings-note">No automatic LIVE substitution or runtime fixture editor.</small></Panel>
      </div>}
      {tab==="System"&&<div className="settings-grid">
        <Panel title="Developer PIN"><div className="settings-stack">{["Current PIN","New PIN","Repeat new PIN"].map(x=><label className="settings-field" key={x}><span>{x}</span><input type="password" disabled value="" readOnly placeholder="Unavailable"/></label>)}</div><button type="button" disabled>Change PIN</button><small className="settings-note">PIN change is not implemented.</small></Panel>
        <Panel title="Configuration Management"><Metric label="Active configuration">Unknown</Metric><Metric label="Last known good">Unknown</Metric><Metric label="Backup / Recovery">Unavailable</Metric><div className="settings-actions">{["Export config","Import config","Restore defaults"].map(x=><button type="button" key={x} disabled>{x}</button>)}</div></Panel>
        <Panel title="System" className="settings-span"><Metric label="Software build">0.1.15-dev</Metric><Metric label="HUD layout">Source maintained · Git</Metric><Metric label="Authorization / Lease">Developer / {lease?.state??"unavailable"}</Metric></Panel>
      </div>}
    </div>
    <footer className="system-footer"><span>YORIK-A · Developer Console · 0.1.15-dev</span><span>Developer authorized · No physical control</span></footer>
    {menu&&<WorkingMenu current="developer" onDeveloper={()=>setMenu(false)} onClose={()=>setMenu(false)} onMain={onMain} onSetup={onSetup} onLighting={onLighting} onStatus={()=>onStatus("Overview")} onArchive={onArchive} onSettings={onSettings} onStartup={onStartup} onLogout={onLogout}/>}
  </main>;
}
