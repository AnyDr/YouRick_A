import {createContext,useContext,useEffect,useRef,useState,type ReactNode} from "react";
import {useDataRuntime} from "../../store/DataRuntimeProvider";
import {sendMaintenancePower,type PowerAction,type PowerReceipt} from "../../services/developerMaintenance";
import {powerPhase,type PowerPhase} from "./powerProgress";

type Tracking={action:PowerAction;boot:string;receipt:PowerReceipt|"SENDING";expired:boolean};
type ProgressContext={tracking:boolean;canStart:boolean;begin:(action:PowerAction)=>boolean;show:()=>void};
const Context=createContext<ProgressContext|null>(null);
export function usePowerProgress(){
  const value=useContext(Context);
  if(!value)throw Error("Missing PowerProgressProvider");
  return value;
}

function heading(phase:PowerPhase,action:PowerAction):string {
  switch(phase){
    case "SENT":return "Command sent";
    case "WAIT_REBOOT":return "Waiting for restart";
    case "WAIT_CONNECTION":return "Waiting for connection";
    case "AUTH_REQUIRED":return "Connected · Login required";
    case "SYNCING":return "Synchronizing";
    case "RESTORED":return "System restored";
    case "UNCHANGED":return action==="shutdown"?"Shutdown not confirmed":"Restart not observed";
    case "REJECTED":return "Command not accepted";
    case "SHUTDOWN_WAIT":return "Shutdown requested";
    case "SHUTDOWN_OFFLINE":return "Connection lost";
  }
}
function description(phase:PowerPhase,action:PowerAction,receipt:Tracking["receipt"]):string {
  switch(phase){
    case "SENT":return "Waiting for acknowledgment from the robot.";
    case "WAIT_REBOOT":return "Waiting for a new Raspberry Pi Boot ID.";
    case "WAIT_CONNECTION":return "Existing connection recovery is active. No command will be repeated.";
    case "AUTH_REQUIRED":return "Use Login to authorize the new session.";
    case "SYNCING":return "Waiting for authorization and current State synchronization.";
    case "RESTORED":return action==="reboot"?"New Boot ID confirmed. Session authorized and synchronized.":"A new boot is online and synchronized. Previous shutdown is not independently confirmed.";
    case "UNCHANGED":return "The original Boot ID is still active. Check system logs; do not repeat the command.";
    case "REJECTED":return "The request was not admitted. Check Control Lease and system status.";
    case "SHUTDOWN_OFFLINE":return "Robot is unreachable. Shutdown cannot be independently confirmed from the terminal.";
    case "SHUTDOWN_WAIT":return receipt==="SENDING"?"Waiting for acknowledgment.":"Waiting for connection loss. Loss of access does not confirm shutdown.";
  }
}

export function PowerProgressProvider({children}:{children:ReactNode}){
  const {sessionState,link,control}=useDataRuntime();
  const [tracking,setTracking]=useState<Tracking|null>(null);
  const [visible,setVisible]=useState(false);
  const operation=useRef<symbol|null>(null);
  const timeout=useRef<ReturnType<typeof setTimeout>|null>(null);
  const bootId=link.hello?.boot_id??null;
  const connected=link.status==="CONNECTED";
  const canStart=sessionState.state==="AUTHENTICATED"&&sessionState.workAllowed&&connected&&bootId!==null&&control.view?.owned===true&&!control.view.link_warning&&control.view.lease_id!==null;
  const phase=tracking?powerPhase(tracking.action,tracking.boot,tracking.receipt,tracking.expired,
    {state:sessionState.state,workAllowed:sessionState.workAllowed,connected,bootId}):null;
  function clear(){
    operation.current=null;
    if(timeout.current!==null){clearTimeout(timeout.current);timeout.current=null;}
    setVisible(false);setTracking(null);
  }
  useEffect(()=>()=>{operation.current=null;if(timeout.current!==null)clearTimeout(timeout.current);},[]);
  useEffect(()=>{
    if(phase!=="RESTORED")return;
    const timer=setTimeout(clear,2000);
    return ()=>clearTimeout(timer);
  },[phase]);
  function begin(action:PowerAction):boolean{
    const lease=control.view;
    if(operation.current!==null||!canStart||bootId===null||!lease?.lease_id)return false;
    const id=Symbol();operation.current=id;
    setTracking({action,boot:bootId,receipt:"SENDING",expired:false});setVisible(true);
    timeout.current=setTimeout(()=>{
      if(operation.current===id)setTracking(value=>value?{...value,expired:true}:null);
      timeout.current=null;
    },20000);
    void sendMaintenancePower(action,lease.generation,lease.lease_id).then(receipt=>{
      if(operation.current===id)setTracking(value=>value?{...value,receipt}:null);
    });
    return true;
  }
  const hide=()=>setVisible(false); // close only hides observation; never cancels or repeats.
  // Authentication/retry controls in the existing shell remain usable.
  const compact=phase==="AUTH_REQUIRED"||phase==="WAIT_CONNECTION"||phase==="SYNCING"||phase==="SHUTDOWN_WAIT"||phase==="SHUTDOWN_OFFLINE";
  return <Context.Provider value={{tracking:tracking!==null,canStart,begin,show:()=>setVisible(true)}}>
    {children}
    {tracking&&visible&&phase&&<div className={"power-progress-layer"+(compact?" power-progress-compact":"")} onClick={e=>e.stopPropagation()}>
      <section className="dialog power-dialog power-progress" role="dialog" aria-modal={!compact} aria-labelledby="power-progress-title">
        <header><h2 id="power-progress-title">{heading(phase,tracking.action)}</h2>
          <button type="button" aria-label="Close status" onClick={hide}>×</button></header>
        <p role="status">{description(phase,tracking.action,tracking.receipt)}</p>
        <small>{tracking.receipt==="SENDING"?"Request transmitted · acknowledgment pending":tracking.receipt==="ACCEPTED"?"OS accepted request":tracking.receipt==="REJECTED"?"Request rejected":"OS acknowledgment not confirmed"}</small>
      </section>
    </div>}
  </Context.Provider>;
}
