// Display-only projection. A confirmed Preview function is not subsystem READY.
import type { SessionSnapshot } from "../../services/previewSession";
import type { LinkSnapshot } from "../../services/stateConnection";
import type { DataRecord } from "../../store/webStateStore";

export type IndicatorState = "unknown"|"checking"|"confirmed"|"stale"|"unavailable"|"invalid"|"partial";
export type Indicator = Readonly<{state:IndicatorState;detail:string}>;
export const STARTUP_COMPUTING_IDS = ["system.uptime","system.memory.total"] as const;
type Records = Readonly<Record<string,DataRecord|null>>;
export const UNKNOWN_INDICATOR:Indicator={state:"unknown",detail:"UNKNOWN · subsystem readiness not confirmed"};
const indicator=(state:IndicatorState,detail:string):Indicator=>({state,detail});
const live=(r:DataRecord|null|undefined)=>r?.source==="LIVE" && r.provenance!=="FIXTURE";
const freshNumber=(r:DataRecord|null|undefined):r is DataRecord&{value:number}=>
  live(r)&&r?.validity==="VALID"&&typeof r.value==="number"&&Number.isFinite(r.value)&&r.value>=0;

// statvfs: available excludes blocks not available to the service identity.
export function rootCapacity(storage:Records) {
  const records=[storage["system.storage.total"],storage["system.storage.free"],storage["system.storage.used"]];
  if(!records.every(freshNumber))return null;
  const [total,available,used]=records.map(r=>r.value);
  if(total<=0||available>total||used>total-available)return null;
  return {total,available,used,unavailable:total-available-used};
}

export function startupIndicators(session:SessionSnapshot,link:LinkSnapshot,computing:Records,storage:Records) {
  let cpu=UNKNOWN_INDICATOR, radio=UNKNOWN_INDICATOR, disk=UNKNOWN_INDICATOR;
  if(session.logoutRequested)return {cpu,radio,disk};
  const https=session.state==="AUTH_REQUIRED"||session.state==="AUTHENTICATED"||session.state==="LOCAL_PREVIEW";
  if(https){
    cpu=indicator("confirmed","Preview Backend reachable; core service readiness unknown");
    radio=indicator("confirmed","HTTPS confirmed; internal links and RSSI unknown");
  }else if(session.state==="UNAVAILABLE"){
    cpu=indicator("unavailable","Preview Backend response unavailable; hardware state unknown");
    radio=indicator("unavailable","HTTPS unavailable; radio signal unknown");
  }else{
    radio=indicator("checking","Checking HTTPS connection");
  }
  if(session.state==="AUTH_REQUIRED"){
    if(session.storageAvailable===true)
      disk=indicator("confirmed","Root filesystem capacity observed (public availability only); SSD health and inspection write readiness unknown");
    else if(session.storageAvailable===false)
      disk=indicator("unavailable","Root filesystem availability not confirmed; write readiness unknown");
  }
  if(https&&session.confirmedAccess){
    if(link.status==="CONNECTING"||link.status==="RECONNECTING")
      radio=indicator("checking","HTTPS confirmed; connecting State WSS");
    else if(link.status==="RETRY_REQUIRED")
      radio=indicator("unavailable","State WSS unavailable; HTTPS confirmed");
    else if(link.status==="CONNECTED")
      radio=session.workAllowed?indicator("confirmed","HTTPS and synchronized State WSS confirmed; internal links and RSSI unknown"):
        indicator("checking","State WSS connected; synchronization not confirmed");
  }
  if(session.confirmedAccess&&https&&session.state!=="AUTH_REQUIRED"&&link.status==="CONNECTED"){
    if(freshNumber(computing["system.uptime"])&&freshNumber(computing["system.memory.total"])&&computing["system.memory.total"].value>0)
      cpu=indicator("confirmed","Preview Backend and OS uptime/RAM telemetry confirmed; core service readiness unknown");
    const records=[storage["system.storage.total"],storage["system.storage.free"],storage["system.storage.used"]];
    if(records.some(r=>live(r)&&r?.validity==="SIGNAL_LOST"))
      disk=indicator("unavailable","Root filesystem telemetry signal lost; write readiness unknown");
    else if(records.some(r=>live(r)&&r?.validity==="INVALID"))
      disk=indicator("invalid","Root filesystem telemetry rejected; write readiness unknown");
    else if(records.some(r=>live(r)&&r?.validity==="STALE"))
      disk=indicator("stale","Root filesystem telemetry stale; write readiness unknown");
    else if(records.some(r=>live(r)&&r?.validity==="UNAVAILABLE"))
      disk=indicator("unavailable","Root filesystem telemetry unavailable; write readiness unknown");
    else if(records.every(freshNumber)){
      disk=rootCapacity(storage)?
        indicator("confirmed","Root filesystem capacity observed; SSD health and inspection write readiness unknown"):
        indicator("invalid","Inconsistent root filesystem capacity; write readiness unknown");
    }
  }
  return {cpu,radio,disk};
}

export function cameraIndicator(state:string|undefined):Indicator {
  switch(state){
    case "READY":return indicator("confirmed","Camera readiness observed");
    case "PARTIAL":return indicator("partial","Partial camera readiness");
    case "UNAVAILABLE":return indicator("unavailable","Camera readiness not confirmed");
    default:return UNKNOWN_INDICATOR;
  }
}

// Green requires fresh OS observations, not merely a reachable HTTPS endpoint.
export function piTelemetry(computing:Records,storage:Records,synchronized:boolean) {
  const unknown={state:"unknown",detail:"Pi 5 · OS telemetry unavailable"} as const;
  if(!synchronized)return unknown;
  const uptime=computing[STARTUP_COMPUTING_IDS[0]],ram=computing[STARTUP_COMPUTING_IDS[1]];
  const records=[uptime,ram,storage["system.storage.total"],storage["system.storage.free"],storage["system.storage.used"]];
  const capacity=rootCapacity(storage);
  if(records.some(r=>live(r)&&r?.validity==="INVALID")||(records.slice(2).every(freshNumber)&&!capacity))
    return {state:"fault",detail:"Pi 5 · Invalid OS telemetry"};
  if(capacity&&(capacity.total-capacity.available)/capacity.total>=.9)
    return {state:"fault",detail:"Pi 5 · Root filesystem capacity critical"};
  if(freshNumber(uptime)&&freshNumber(ram)&&ram.value>0&&capacity){
    if((capacity.total-capacity.available)/capacity.total>=.8)return {state:"partial",detail:"Pi 5 · Root filesystem capacity warning"};
    return {state:"confirmed",detail:"Pi 5 · Fresh uptime, RAM and root filesystem capacity; not a safety or writer readiness verdict"};
  }
  return records.some(r=>live(r))?{state:"partial",detail:"Pi 5 · OS telemetry incomplete or stale"}:unknown;
}
