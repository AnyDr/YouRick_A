import {useEffect,useRef,useState} from "react";
import {useDataRuntime} from "../../store/DataRuntimeProvider";
import {controlStatus,reservationTime,type ControlStatus} from "../../services/controlPresentation";

// One presentation owner across all screens. No authority, requests or timer
// for the reservation: the displayed seconds come directly from server snapshots.
export function ControlNotice(){
  const {sessionState,control}=useDataRuntime();
  const status=controlStatus(sessionState.role,control);
  const previous=useRef<ControlStatus|null>(null);
  const observed=useRef(false);
  const [notice,setNotice]=useState("");
  const [dismissed,setDismissed]=useState<string|null>(null);
  const generation=control.view?.generation??null;
  const reservation=sessionState.role==="INSPECTOR"&&control.view?.reserved_role==="DEVELOPER"&&status==="RESERVED";
  useEffect(()=>{
    if(sessionState.role!=="INSPECTOR"){previous.current=null;observed.current=false;setNotice("");return;}
    const old=previous.current;previous.current=status;
    const hadAuthorityStatus=observed.current;
    if(status==="CONTROL"||status==="OVERRIDDEN"||status==="RESERVED")observed.current=true;
    if(status==="OVERRIDDEN"&&old!=="OVERRIDDEN"&&old!=="RESERVED")setNotice("Control overridden by Developer");
    else if(status==="CONTROL"&&hadAuthorityStatus&&old!==null&&old!=="CONTROL"&&old!=="SYNCING"&&old!=="WARNING")setNotice("Control restored");
    else if(old!==status)setNotice("");
  },[status,sessionState.role]);
  useEffect(()=>{if(!notice)return;const id=setTimeout(()=>setNotice(""),5000);return ()=>clearTimeout(id);},[notice]);
  if(sessionState.role!=="INSPECTOR")return null;
  if(reservation&&dismissed!==generation)return <aside className="control-notice reservation-notice" role="status">
    <strong>Developer connection lost</strong><span>Control reserved · {reservationTime(control.view?.reservation_seconds??0)}</span>
    <button type="button" aria-label="Dismiss control notification" onClick={()=>setDismissed(generation)}>×</button></aside>;
  return notice?<aside className="control-notice" role="status"><strong>{notice}</strong>
    <button type="button" aria-label="Dismiss control notification" onClick={()=>setNotice("")}>×</button></aside>:null;
}
