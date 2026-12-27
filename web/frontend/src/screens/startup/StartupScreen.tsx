import {controlStatus} from "../../services/controlPresentation";
import type { ReactNode } from "react";
import { PinDialog } from "./PinDialog";
import type { SessionState } from "../../services/previewSession";
import { InitialConnectionNotice } from "../../components/dialogs/ConnectionRecovery";
import type { RecoveryView } from "../../components/dialogs/recoveryPresentation";
import { useDataRuntime, useLiveGroup } from "../../store/DataRuntimeProvider";
import { STORAGE_IDS, CAMERA_STATUS_IDS, cameraAvailability } from "../system_status/livePresentation";
import { startupIndicators, cameraIndicator, STARTUP_COMPUTING_IDS, UNKNOWN_INDICATOR, type Indicator } from "./startupStatus";

const BADGE:Record<Indicator["state"],string>={unknown:"?",checking:"",confirmed:"✓",stale:"◷",unavailable:"—",invalid:"!",partial:"!"};

const left = [
  ["Power", "battery"], ["Computing", "cpu"], ["Storage", "storage"],
  ["Communication", "radio"], ["Motion", "motion"],
] as const;
const right = [
  ["Inspection cameras", "camera"], ["Navigation camera", "camera"], ["Lighting", "light"],
  ["LiDAR", "lidar"], ["Navigation", "nav"],
] as const;

const symbols: Record<string, ReactNode> = {
  battery: <><rect x="4" y="9" width="25" height="18" rx="3"/><path d="M29 15h3v6h-3M9 18h6m-3-3v6M20 18h5"/></>,
  cpu: <><rect x="8" y="8" width="20" height="20" rx="3"/><rect x="13" y="13" width="10" height="10"/><path d="M13 3v5m10-5v5M13 28v5m10-5v5M3 13h5m-5 10h5m25-10h-5m5 10h-5"/></>,
  storage: <><rect x="5" y="8" width="26" height="20" rx="3"/><path d="M5 21h26m-6 3h2"/></>,
  radio: <><path d="M4 13a21 21 0 0 1 28 0M9 19a13 13 0 0 1 18 0m-13 6a5 5 0 0 1 8 0"/><circle cx="18" cy="30" r="1"/></>,
  motion: <><circle cx="18" cy="18" r="14.5" strokeWidth="2"/><circle cx="18" cy="18" r="9.5"/><circle cx="18" cy="18" r="2.5"/><path d="M18 15.5V8.5M20.4 17.2l6.6-2.2M19.5 20l4.1 5.7M16.5 20l-4.1 5.7M15.6 17.2 9 15M18 3.5v3M28.2 7.8l-2.1 2.1M32.5 18h-3M28.2 28.2l-2.1-2.1M18 32.5v-3M7.8 28.2l2.1-2.1M3.5 18h3M7.8 7.8l2.1 2.1"/></>,
  camera: <><rect x="4" y="10" width="28" height="21" rx="3"/><path d="M10 10l3-5h10l3 5"/><circle cx="18" cy="20" r="6"/></>,
  light: <><circle cx="18" cy="15" r="8"/><path d="M13 23v4h10v-4m-9 7h8M18 1v3M4 15h3m22 0h3M6 4l4 4m20-4-4 4"/></>,
  lidar: <><rect x="2.5" y="3.5" width="31" height="29" rx="4"/><circle cx="18" cy="18" r="11.5"/><circle cx="18" cy="18" r="5.75" opacity=".65"/><path d="M18 18V6.5a11.5 11.5 0 0 1 9.96 5.75Z" fill="currentColor" opacity=".2" stroke="none"/><path d="M18 18 27.96 12.25"/><circle cx="18" cy="18" r="1" fill="currentColor" stroke="none"/><circle cx="12" cy="11.5" r="1.5" fill="currentColor" stroke="none"/><circle cx="23.5" cy="24" r="1.5" fill="currentColor" stroke="none"/></>,
  nav: <><circle cx="18" cy="18" r="14"/><path d="m23 10-3 10-8 6 3-10z"/></>,
};

function Subsystem({ label, kind, status=UNKNOWN_INDICATOR, count }: { label: string; kind: string; status?:Indicator; count?:string }) {
  const description=label+": "+status.detail+(count?" · "+count+" cameras ready":"");
  return <div className={"subsystem "+status.state} title={description} aria-label={description} role="img">
    <svg viewBox="0 0 36 36" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">{symbols[kind]}</svg>
    <span className={count?"subsystem-count":"subsystem-badge"} aria-hidden="true">{count??BADGE[status.state]}</span>
  </div>;
}

export function StartupScreen({ session,pending,workAllowed,logoutRequested,message,pinOpen,onLogin,onObserve,onPin,onCancelPin,onLogout,recovery,onRetry }: {
  session:SessionState; pending:boolean; workAllowed:boolean; logoutRequested:boolean; message:string; pinOpen:boolean;
  onLogin:()=>void; onObserve:()=>void; onPin:(pin:string)=>void; onCancelPin:()=>void; onLogout?:()=>void; recovery?:RecoveryView; onRetry?:()=>void;
}) {
  const authorized=workAllowed;
  const {sessionState,link,control}=useDataRuntime();
  // Observe admitted baseline records during synchronization. The hook cannot
  // acquire periodic demand until the Runtime permits it. No independent gate.
  const visibleData=sessionState.confirmedAccess&&!logoutRequested&&
    (session==="AUTHENTICATED"||session==="LOCAL_PREVIEW")&&link.status==="CONNECTED";
  const computing=useLiveGroup(STARTUP_COMPUTING_IDS,visibleData);
  const storage=useLiveGroup(STORAGE_IDS,visibleData);
  const cameras=useLiveGroup(CAMERA_STATUS_IDS,visibleData);
  const course=session==="AUTH_REQUIRED"?sessionState.cameraAvailability?.course:cameraAvailability(cameras.records,CAMERA_STATUS_IDS.slice(4),cameras.status==="READY"&&visibleData).state;
  const cameraCount=session==="AUTH_REQUIRED"?sessionState.cameraAvailability?.ready:cameraAvailability(cameras.records,CAMERA_STATUS_IDS,cameras.status==="READY"&&visibleData).ready;
  const cameraState=cameraCount===5?"READY":typeof cameraCount==="number"?(cameraCount>0?"PARTIAL":"UNAVAILABLE"):"UNKNOWN";
  const {cpu,radio,disk}=startupIndicators(sessionState,link,computing.records,storage.records);
  const statuses:Partial<Record<string,Indicator>>={cpu,radio,storage:disk};
  const connectionDetail=recovery?.detail??(logoutRequested?"Working screens locked · Retry logout when reachable":(authorized||session==="AUTH_REQUIRED")?"":"Retrying local development connection…");
  return <main className="startup">
    <header className="brand"><h1>YORIK</h1><p>BLADE INSPECTION SYSTEM</p></header>
    <section className="visual" aria-label="Robot overview">
      <div className="subsystems">{left.map(([label, kind]) => <Subsystem key={label} label={label} kind={kind} status={statuses[kind]}/>)}</div>
      <div className="opening-sign">
        <div className="opening-stripe" aria-hidden="true"/>
        <div className="opening-copy">
          <h2>OPENING SOON</h2>
          <p>Some assembly required.</p>
        </div>
        <div className="opening-stripe" aria-hidden="true"/>
      </div>
      <div className="subsystems">{right.map(([label, kind]) => <Subsystem key={label} label={label==="Inspection cameras"?"All cameras":label} kind={kind} status={kind==="camera"?cameraIndicator(label==="Inspection cameras"?cameraState:course):undefined} count={label==="Inspection cameras"?(cameraCount??"—")+"/5":undefined}/>)}</div>
    </section>
    <h2 className="identity">YORIK-A</h2>
    <section className="connection" aria-live="polite">
      <div className={authorized?"link available":session==="AUTH_REQUIRED"?"link awaiting":"link searching"} aria-hidden="true">{authorized?"✓":session==="AUTH_REQUIRED"?"?":"·"}</div>
      <h3>{recovery?.heading??(logoutRequested?"LOGOUT NOT CONFIRMED":session==="AUTH_REQUIRED"?"AUTHENTICATION REQUIRED":session==="AUTHENTICATED"?"DEVELOPMENT SESSION AUTHENTICATED":session==="LOCAL_PREVIEW"?"LOCAL DEVELOPMENT PREVIEW":session==="CHECKING"?"CHECKING CONNECTION":"WAITING FOR BACKEND")}</h3>
      {connectionDetail&&<p>{connectionDetail}</p>}
      {authorized&&(sessionState.role==="INSPECTOR"||sessionState.role==="DEVELOPER")&&<p data-control-status={controlStatus(sessionState.role,control)}>{controlStatus(sessionState.role,control)}</p>}
      {recovery?.diagnostic&&!authorized&&session!=="AUTH_REQUIRED"&&<p className="recovery-diagnostic">{recovery.diagnostic}</p>}
    </section>
    <footer className="startup-footer"><span>V 01.15</span>
      <button className="startup-login" type="button" disabled={(!authorized&&session!=="AUTH_REQUIRED")||pending||logoutRequested} onClick={onLogin}>{pending&&session==="CHECKING"&&!logoutRequested?"Checking…":"LOGIN"}</button>
      <div className="startup-actions">
        {logoutRequested&&<button type="button" disabled={!onLogout||pending} onClick={onLogout}>Retry logout</button>}
        <button className="startup-retry" type="button" disabled={!recovery?.retryAvailable||!onRetry||pending} onClick={onRetry}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 7v5h-5M4 17v-5h5M4.6 9a8 8 0 0 1 13.6-4L20 7M4 17l2 2a8 8 0 0 0 13.4-4"/></svg>Retry Connection</button>
      </div>
    </footer>
    {recovery?.initialNotice&&!pinOpen&&<InitialConnectionNotice/>}
    {message&&!pinOpen&&!recovery?.initialNotice&&<div role="status" className="session-notice">{message}</div>}
    {pinOpen&&<PinDialog pending={pending} message={message} onSubmit={onPin} onClose={onCancelPin} onObserve={session==="AUTH_REQUIRED"&&!logoutRequested?onObserve:undefined}/>}

  </main>;
}
