import { useLayoutEffect, useRef, useState, type ReactNode, type SyntheticEvent } from "react";
import { WorkInputBlocked } from "../controls/WorkInputContext";
import type { RecoveryView } from "./recoveryPresentation";

// Mounted only for the current exhausted initial window. Closing the notice
// changes local presentation only; a new window unmounts and resets it.
export function InitialConnectionNotice() {
  const [dismissed,setDismissed]=useState(false);
  const close=useRef<HTMLButtonElement>(null);
  useLayoutEffect(()=>{close.current?.focus();},[]);
  if(dismissed)return null;
  return <div className="overlay connection-notice" onKeyDown={e=>{
    if(e.key==="Escape"){e.preventDefault();setDismissed(true);}
    if(e.key==="Tab"){e.preventDefault();close.current?.focus();}
  }}>
    <section className="dialog" role="dialog" aria-modal="true" aria-labelledby="connection-notice-title">
      <h2 id="connection-notice-title">Connection failed</h2>
      <p>Check robot power and Wi-Fi. Use Retry Connection to start a new connection cycle.</p>
      <div className="actions"><button ref={close} type="button" onClick={()=>setDismissed(true)}>OK</button></div>
    </section>
  </div>;
}

function RecoveryOverlay({view,onRetry,onLogout}:{view:RecoveryView;onRetry:()=>void;onLogout?:()=>void}) {
  const panel=useRef<HTMLElement>(null);
  const [since]=useState(()=>performance.now()-view.elapsedMs);
  useLayoutEffect(()=>{panel.current?.focus();},[]);
  // Use existing owner-driven renders, no new polling/clock timer.
  const seconds=Math.floor(Math.max(view.elapsedMs,performance.now()-since)/1000);
  return <div className="overlay connection-recovery">
    <section ref={panel} tabIndex={-1} className="dialog" role="dialog" aria-modal="true" aria-labelledby="connection-recovery-title">
      {view.authorizing&&<div className="authorization-spinner" aria-hidden="true"/>}
      <h2 id="connection-recovery-title">{view.heading}</h2>
      <p>{view.detail}</p>
      {!view.authorizing&&<p>Recovery elapsed: {seconds} s · Work locked</p>}
      {view.diagnostic&&<p className="recovery-diagnostic">{view.diagnostic}</p>}
      {!view.authorizing&&<div className="actions">
        <button type="button" disabled={!view.retryAvailable} onClick={onRetry}>Retry Connection</button>
        {onLogout&&<button type="button" onClick={onLogout}>Logout</button>}
      </div>}
    </section>
  </div>;
}

// Keep the work subtree mounted throughout same-context recovery. Inert covers
// native keyboard/pointer input; capture guards also reject retained events.
// Local hold/gesture owners cancel their pending actions via the context.
export function RecoveryBoundary({view,onRetry,onLogout,children,inputBlocked=false}:{view:RecoveryView;onRetry:()=>void;onLogout?:()=>void;children:ReactNode;inputBlocked?:boolean}) {
  const blocked=view.destination!=="WORK"||inputBlocked;
  const stop=(event:SyntheticEvent)=>{if(blocked){event.preventDefault();event.stopPropagation();}};
  return <WorkInputBlocked.Provider value={blocked}>
    <div className="recovery-work" inert={blocked} onClickCapture={stop} onPointerDownCapture={stop}
      onPointerMoveCapture={stop} onPointerUpCapture={stop} onKeyDownCapture={stop} onKeyUpCapture={stop}
      onChangeCapture={stop} onSubmitCapture={stop}>{children}</div>
    {view.destination!=="WORK"&&<RecoveryOverlay view={view} onRetry={onRetry} onLogout={onLogout}/>}
  </WorkInputBlocked.Provider>;
}
