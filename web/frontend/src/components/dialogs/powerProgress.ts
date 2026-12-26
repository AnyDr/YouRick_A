import type {PowerAction,PowerReceipt} from "../../services/developerMaintenance";

// No transport or timer ownership: project existing authenticated WSS evidence.
export type PowerPhase="SENT"|"WAIT_REBOOT"|"WAIT_CONNECTION"|"AUTH_REQUIRED"|"SYNCING"|"RESTORED"|"UNCHANGED"|"REJECTED"|"SHUTDOWN_WAIT"|"SHUTDOWN_OFFLINE";
export type PowerObservation={state:string;workAllowed:boolean;connected:boolean;bootId:string|null};
export function powerPhase(action:PowerAction,previousBoot:string,receipt:PowerReceipt|"SENDING",expired:boolean,observation:PowerObservation):PowerPhase {
  const {state,workAllowed,connected,bootId}=observation;
  if(workAllowed&&connected&&bootId!==null&&bootId!==previousBoot)return "RESTORED";
  if(receipt==="REJECTED")return "REJECTED";
  if(state==="AUTH_REQUIRED")return "AUTH_REQUIRED";
  if(!workAllowed){
    if(connected)return "SYNCING";
    return action==="shutdown"?"SHUTDOWN_OFFLINE":"WAIT_CONNECTION";
  }
  if(receipt==="SENDING")return "SENT";
  if(expired)return "UNCHANGED";
  return action==="shutdown"?"SHUTDOWN_WAIT":"WAIT_REBOOT";
}

// An owned logical lease alone does not permit the isolated Power endpoint.
export function powerCapabilityReady(eligible:boolean,state:string,pending:boolean):boolean {
  return eligible&&state==="READY"&&!pending;
}
