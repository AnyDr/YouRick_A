import {createContext,useContext,useEffect,useRef,useState,type ReactNode} from "react";
import {useDataRuntime} from "../../store/DataRuntimeProvider";
import {type PowerAction,type PowerReceipt} from "../../services/developerMaintenance";
import {powerPhase,powerCapabilityReady,type PowerPhase} from "./powerProgress";

type Tracking={action:PowerAction;boot:string;request:string;receipt:PowerReceipt|"SENDING";reason:string;expired:boolean};
type ProgressContext={tracking:boolean;available:boolean;canStart:boolean;maintenance:{state:string;pending:boolean;message:string};begin:(action:PowerAction)=>boolean;show:()=>void};
const Context=createContext<ProgressContext|null>(null);
export function usePowerProgress(){
  const value=useContext(Context);
  if(!value)throw Error("Missing PowerProgressProvider");
  return value;
}

function heading(phase:PowerPhase,action:PowerAction):string {
  switch(phase){
    case "SENT":return "Request sent";
    case "WAIT_REBOOT":return "Restart pending";
    case "WAIT_CONNECTION":return "Reconnecting";
    case "AUTH_REQUIRED":return "Login required";
    case "SYNCING":return "Synchronizing";
    case "RESTORED":return "System restored";
    case "UNCHANGED":return action==="shutdown"?"Shutdown not confirmed":"Restart not confirmed";
    case "REJECTED":return "Request rejected";
    case "SHUTDOWN_WAIT":return "Shutdown requested";
    case "SHUTDOWN_OFFLINE":return "Connection lost";
  }
}
function description(phase:PowerPhase,action:PowerAction,receipt:Tracking["receipt"]):string {
  switch(phase){
    case "SENT":return "Awaiting acknowledgment.";
    case "WAIT_REBOOT":return "Waiting for a new boot.";
    case "WAIT_CONNECTION":return "Waiting for the robot. No repeat request.";
    case "AUTH_REQUIRED":return "Connection restored. Log in to continue.";
    case "SYNCING":return "Restoring session and State.";
    case "RESTORED":return action==="reboot"?"New boot confirmed. Session synchronized.":"New boot synchronized. Previous shutdown unverified.";
    case "UNCHANGED":return "Previous boot still active. Check logs; do not repeat.";
    case "REJECTED":return "Check Control Lease and system status.";
    case "SHUTDOWN_OFFLINE":return "Robot unreachable. Shutdown unconfirmed.";
    case "SHUTDOWN_WAIT":return receipt==="SENDING"?"Waiting for acknowledgment.":"Waiting for connection loss. Shutdown not yet confirmed.";
  }
}

export function PowerProgressProvider({children}:{children:ReactNode}){
  const {sessionState,link,control,requestPower,clearPower}=useDataRuntime();
  const [tracking,setTracking]=useState<Tracking|null>(null);
  const [visible,setVisible]=useState(false);
  const operation=useRef<symbol|null>(null);
  const timeout=useRef<ReturnType<typeof setTimeout>|null>(null);
  const bootId=link.hello?.boot_id??null;
  const connected=link.status==="CONNECTED";
  const eligible=sessionState.state==="AUTHENTICATED"&&sessionState.workAllowed&&connected&&bootId!==null&&control.view?.owned===true&&!control.view.link_warning&&!control.view.protection_active&&control.view.lease_id!==null;
  const available=control.view?.power_available===true;
  const reason=control.view?.power_block_reason;
  const maintenance={state:!available?"DISABLED":!eligible?"LEASE_REQUIRED":reason===""?"READY":"BLOCKED",
    pending:false,message:reason??"Power availability not confirmed."};
  const canStart=powerCapabilityReady(eligible,maintenance.state,maintenance.pending);
  const phase=tracking?powerPhase(tracking.action,tracking.boot,tracking.receipt,tracking.expired,
    {state:sessionState.state,workAllowed:sessionState.workAllowed,connected,bootId}):null;
  function clear(){
    operation.current=null;
    clearPower();
    if(timeout.current!==null){clearTimeout(timeout.current);timeout.current=null;}
    setVisible(false);setTracking(null);
  }
  useEffect(()=>()=>{operation.current=null;if(timeout.current!==null)clearTimeout(timeout.current);},[]);
  useEffect(()=>{
    if(phase!=="RESTORED")return;
    const timer=setTimeout(clear,2000);
    return ()=>clearTimeout(timer);
  },[phase]);
  useEffect(()=>{
    const p=control.power;
    if(!p)return;
    setTracking(value=>{
      if(!value||value.request!==p.request_id)return value;
      const receipt:Tracking["receipt"]=p.state==="COMPLETED"?"ACCEPTED":
        ["FAILED","REJECTED"].includes(p.state)?"REJECTED":
        ["UNCERTAIN","OUTCOME_UNKNOWN"].includes(p.state)?"UNCONFIRMED":"SENDING";
      return value.receipt===receipt&&value.reason===p.reason?value:{...value,receipt,reason:p.reason};
    });
  },[control.power]);
  function begin(action:PowerAction):boolean{
    const lease=control.view;
    if(operation.current!==null||!canStart||bootId===null||!lease?.lease_id)return false;
    const request=requestPower(action);
    if(request===null)return false;
    const id=Symbol();operation.current=id;
    setTracking({action,boot:bootId,request,receipt:"SENDING",reason:"AWAITING_SCH",expired:false});setVisible(true);
    timeout.current=setTimeout(()=>{
      if(operation.current===id)setTracking(value=>value?{...value,expired:true}:null);
      timeout.current=null;
    },20000);

    return true;
  }
  const hide=()=>{if(phase==="REJECTED"&&control.power?.state==="REJECTED")clear();else setVisible(false);}; // close only hides observation; never cancels or repeats.
  // Authentication/retry controls in the existing shell remain usable.
  const compact=phase==="AUTH_REQUIRED"||phase==="WAIT_CONNECTION"||phase==="SYNCING"||phase==="SHUTDOWN_WAIT"||phase==="SHUTDOWN_OFFLINE";
  // Style only: existing power phase and all observation/admission decisions stay unchanged.
  const tone=phase==="RESTORED"?"status-success":phase==="REJECTED"||phase==="UNCHANGED"?"status-danger":phase==="AUTH_REQUIRED"||phase==="SHUTDOWN_OFFLINE"?"status-warning":"status-info";
  const waiting=tone==="status-info";
  return <Context.Provider value={{tracking:tracking!==null,available,canStart,maintenance,begin,show:()=>setVisible(true)}}>
    {children}
    {tracking&&visible&&phase&&<div className={"power-progress-layer"+(compact?" power-progress-compact":"")} onClick={e=>e.stopPropagation()}>
      <section className={"dialog power-dialog power-progress status-panel "+tone} role="dialog" aria-modal={!compact} aria-labelledby="power-progress-title">
        <span className={"status-panel-icon"+(waiting?" status-panel-spinner":"")} aria-hidden="true">{waiting?"":phase==="RESTORED"?"✓":"!"}</span>
        <div className="status-panel-copy" role="status">
          <span className="status-panel-kicker">{tracking.action==="reboot"?"Restart":"Shutdown"}</span>
          <h2 className="status-panel-title" id="power-progress-title">{heading(phase,tracking.action)}</h2>
          <p className="status-panel-detail">{description(phase,tracking.action,tracking.receipt)}</p>
          {tracking.reason&&<span className="status-panel-receipt">{tracking.reason}</span>}
          {phase!=="RESTORED"&&phase!=="REJECTED"&&tracking.receipt!=="SENDING"&&<span className="status-panel-receipt">{tracking.receipt==="ACCEPTED"?"OS accepted request":tracking.receipt==="REJECTED"?"Request rejected":"OS acknowledgment unconfirmed"}</span>}
        </div>
        <button className="status-panel-close" type="button" aria-label="Close status" onClick={hide}>×</button>
      </section>
    </div>}
  </Context.Provider>;
}
