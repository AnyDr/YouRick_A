import type {ControlSnapshot} from "./controlChannel";

export type ControlStatus="CONTROL"|"OVERRIDDEN"|"RESERVED"|"STANDBY"|"WARNING"|"LOST"|"BLOCKED"|"SYNCING";
export function controlStatus(role:string|null,control:ControlSnapshot):ControlStatus {
  const v=control.view;
  if(!v)return control.lost?"LOST":"SYNCING";
  if(v.protection_active||v.state==="TRANSFER_PENDING"||
    (v.state==="INHIBITED"&&!["OWNER_RELEASED","OWNER_LOGOUT","OWNER_SESSION_INVALID","RESERVATION_EXPIRED"].includes(v.reason)))return "BLOCKED";
  if(v.owned)return v.link_warning?"WARNING":"CONTROL";
  if(v.state==="RESERVED")return "RESERVED";
  if(role==="INSPECTOR"&&v.owner_role==="DEVELOPER")return "OVERRIDDEN";
  return "STANDBY";
}
export function reservationTime(seconds:number):string {
  return String(Math.floor(seconds/60)).padStart(2,"0")+":"+String(seconds%60).padStart(2,"0");
}
