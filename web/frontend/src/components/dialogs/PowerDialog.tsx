import {useContext,useEffect,useRef,useState,type PointerEvent} from "react";
import {slideOffset,slideReleased,type SlideDrag} from "./powerSlide";
import {usePowerProgress} from "./PowerProgressProvider";
import {WorkInputBlocked} from "../controls/WorkInputContext";
import {PinDialog} from "../../screens/startup/PinDialog";
import {requiresDeveloperPin,useDeveloperMaintenance,type PowerAction} from "../../services/developerMaintenance";

function PowerSlide({action,disabled,onComplete}:{action:PowerAction;disabled:boolean;onComplete:()=>void}){
  const track=useRef<HTMLDivElement>(null);
  const drag=useRef<SlideDrag|null>(null);
  const [offset,setOffset]=useState(0);
  const [keyboard,setKeyboard]=useState(0);
  function reset(){drag.current=null;setOffset(0);setKeyboard(0);}
  useEffect(()=>{
    const cancel=()=>reset();
    window.addEventListener("blur",cancel);
    document.addEventListener("visibilitychange",cancel);
    return ()=>{window.removeEventListener("blur",cancel);document.removeEventListener("visibilitychange",cancel);};
  },[]);
  useEffect(()=>{if(disabled)reset();},[disabled]);
  function start(e:PointerEvent<HTMLButtonElement>){
    if(disabled||drag.current||!e.isPrimary||e.button!==0||!track.current)return;
    const travel=track.current.clientHeight-e.currentTarget.offsetHeight-8;
    if(travel<=0)return;
    e.preventDefault();e.currentTarget.setPointerCapture(e.pointerId);
    drag.current={id:e.pointerId,y:e.clientY,travel};setKeyboard(0);
  }
  function move(e:PointerEvent<HTMLButtonElement>){
    const value=drag.current;if(!value||value.id!==e.pointerId||disabled)return;
    setOffset(slideOffset(value,e.clientY));
  }
  function end(e:PointerEvent<HTMLButtonElement>){
    const value=drag.current;if(!value||value.id!==e.pointerId)return;
    const completed=slideReleased(value,e.pointerId,e.clientY,disabled);
    reset();
    if(e.currentTarget.hasPointerCapture(e.pointerId))e.currentTarget.releasePointerCapture(e.pointerId);
    if(completed)onComplete();
  }
  const shutdown=action==="shutdown";
  const label=shutdown?"Shutdown":"Restart";
  return <div className={"power-slide "+(shutdown?"power-off":"power-reboot")}>
    <strong>{label}</strong>
    <div className="power-track" ref={track}>
      <svg className="power-target" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="m6 15 6-6 6 6"/></svg>
      <button type="button" className="power-thumb" aria-label={"Slide up to "+label}
        disabled={disabled} onPointerDown={start} onPointerMove={move} onPointerUp={end}
        onLostPointerCapture={reset} onPointerCancel={reset} onBlur={reset}
        onKeyDown={e=>{
          if(disabled||drag.current)return;
          if(e.key==="ArrowUp"||e.key==="ArrowDown"){
            e.preventDefault();setKeyboard(v=>Math.max(0,Math.min(4,v+(e.key==="ArrowUp"?1:-1))));
          }else if(e.key==="Enter"&&keyboard===4){e.preventDefault();reset();onComplete();}
        }} style={{transform:"translateY(-"+(offset||keyboard*Math.max(0,(track.current?.clientHeight??60)-60)/4)+"px)"}}>
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d={shutdown?"M12 3v9M6 5a9 9 0 1 0 12 0":"M20 5v6h-6M20 11a8 8 0 1 0-2 7"}/>
        </svg>
      </button>
    </div>
    <small>Slide up</small>
  </div>;
}

export function PowerDialog({onClose,onSubmitted}:{onClose:()=>void;onSubmitted:()=>void}){
  const blocked=useContext(WorkInputBlocked);
  const maintenance=useDeveloperMaintenance();
  const [confirm,setConfirm]=useState(false);
  const progress=usePowerProgress();
  useEffect(()=>{if(blocked)onClose();},[blocked,onClose]);
  const {state,pending,message}=maintenance;
  function submit(action:PowerAction){
    if(blocked||pending||state!=="READY")return;
    if(progress.begin(action)){setConfirm(false);onSubmitted();}
  }
  if(requiresDeveloperPin(state))return <div onClick={e=>e.stopPropagation()}>
    <PinDialog pending={pending} message={message} title="Developer Authorization" prompt="Enter separate Developer PIN for Pi maintenance."
      submitLabel="Unlock" onSubmit={maintenance.authorize} onClose={onClose}/>
  </div>;
  const terminal=state==="POWER_PENDING"||state==="POWER_ACCEPTED"||state==="POWER_UNCONFIRMED";
  const ready=state==="READY"&&!pending&&!terminal&&!blocked&&progress.canStart&&!progress.tracking;
  return <div className="overlay power-dialog-layer" onClick={e=>{e.stopPropagation();if(!pending)onClose();}}>
    <section className="dialog power-dialog" role="dialog" aria-modal="true" aria-labelledby="power-dialog-title"
      onClick={e=>e.stopPropagation()} onKeyDown={e=>{if(e.key==="Escape"&&!pending){if(confirm)setConfirm(false);else onClose();}}}>
      <header><h2 id="power-dialog-title">{confirm?"Confirm shutdown":"Power control"}</h2>
        <button type="button" aria-label="Close power control" disabled={pending} onClick={onClose}>×</button></header>
      {confirm?<><p>Are you sure? Raspberry Pi will shut down. Remote access will be lost until it is powered on again.</p>
        <div className="actions"><button type="button" onClick={()=>setConfirm(false)}>Cancel</button><button type="button" className="power-confirm" disabled={!ready} onClick={()=>submit("shutdown")}>Shutdown</button></div></>:
        <><p className="power-scope">Isolated Pi · Developer maintenance only</p>
        {ready?<div className="power-sliders">
          <PowerSlide action="shutdown" disabled={!ready} onComplete={()=>setConfirm(true)}/>
          <PowerSlide action="reboot" disabled={!ready} onComplete={()=>submit("reboot")}/>
        </div>:<p role="status">{pending||state==="CHECKING"?"Checking / sending request…":state==="POWER_ACCEPTED"?"Power request accepted by OS. Completion not confirmed.":state==="POWER_PENDING"?"Power request pending. Do not repeat.":state==="POWER_UNCONFIRMED"?"Power request unconfirmed. Do not repeat; check system status.":state==="DISABLED"?"Power maintenance disabled on robot.":state==="READY"&&!progress.canStart?"Current authenticated Boot ID required.":message||"Power control unavailable."}</p>}
        {state==="UNAVAILABLE"&&!pending&&<button type="button" onClick={maintenance.check}>Retry status</button>}
        </>}
    </section>
  </div>;
}
