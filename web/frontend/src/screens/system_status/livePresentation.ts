import type { DataRecord, Validity } from "../../store/webStateStore";
import type { SessionSnapshot } from "../../services/previewSession";
import type { ControlSnapshot } from "../../services/controlChannel";
import type { LiveGroupView } from "../../store/DataRuntimeProvider";

// Empty selection means the unfiltered "All" view. Selected severities
// are independent toggles; keep ledger order and every loaded record intact.
export const EVENT_SEVERITY_FILTERS=["All","Critical","Degraded","Warning","Notice","Normal"] as const;
export type EventSeverityFilter=typeof EVENT_SEVERITY_FILTERS[number];
export type EventSeverity=Exclude<EventSeverityFilter,"All">;
export function eventSeverityPressed(selected:readonly EventSeverity[],label:EventSeverityFilter):boolean {
  return label==="All"?selected.length===0:selected.includes(label);
}
export function toggleEventSeverity(selected:readonly EventSeverity[],label:EventSeverityFilter):EventSeverity[] {
  if(label==="All")return [];
  return selected.includes(label)?selected.filter(v=>v!==label):[...selected,label];
}
export function eventSeverityMatches(selected:readonly EventSeverity[],severity:string):boolean {
  return selected.length===0||selected.some(v=>v.toUpperCase()===severity);
}

export const COMPUTING_IDS = [
  "system.identity.model","system.uptime","system.cpu.utilization","system.cpu.cores",
  "system.cpu.temperature","system.cpu.load_average","system.cooling.fan_speed",
  "system.memory.total","system.memory.available","system.memory.swap.total","system.memory.swap.free"
] as const;
export const STORAGE_IDS = ["system.storage.total","system.storage.free","system.storage.used"] as const;
export const NETWORK_IDS = ["network.interfaces","network.profile"] as const;
export const DJI_BATTERY_IDS = ["power.battery.dji.soc"] as const;
export const DJI_POWER_IDS = [...DJI_BATTERY_IDS,"power.battery.dji.voltage","power.battery.dji.current",
  "power.battery.dji.temperature","power.battery.dji.power"] as const;
export const MOTION_VELOCITY_IDS = ["motion.velocity.x.measured","motion.velocity.y.measured","motion.yaw_rate.measured"] as const;
export const WHEEL_RPM_IDS = ["motion.wheel.fr.rpm.measured","motion.wheel.fl.rpm.measured",
  "motion.wheel.rl.rpm.measured","motion.wheel.rr.rpm.measured"] as const;
export const WHEEL_NAMES = ["FR","FL","RL","RR"] as const;
export const MOTION_ESC_ID = "motion.wheels.esc";
export const MOTION_POSE_ID = "motion.odometry.encoder_pose";
export const MOTION_STATUS_ID = "motion.propulsion.status";
export const DJI_IMU_IDS = ["motion.dji.imu.acceleration.x","motion.dji.imu.angular_velocity.x",
  "motion.dji.imu.acceleration.y","motion.dji.imu.angular_velocity.y",
  "motion.dji.imu.acceleration.z","motion.dji.imu.angular_velocity.z"] as const;
export const DJI_ATTITUDE_IDS = ["motion.dji.attitude.roll","motion.dji.attitude.pitch","motion.dji.attitude.yaw"] as const;
export const MOTION_FEEDBACK_IDS = [...MOTION_VELOCITY_IDS,...WHEEL_RPM_IDS,MOTION_ESC_ID,MOTION_POSE_ID,MOTION_STATUS_ID] as const;
export const DJI_NAVIGATION_IDS = [...DJI_IMU_IDS,...DJI_ATTITUDE_IDS,MOTION_POSE_ID] as const;
export type PropulsionId = typeof DJI_POWER_IDS[number] | typeof MOTION_VELOCITY_IDS[number] |
  typeof WHEEL_RPM_IDS[number] | typeof DJI_IMU_IDS[number] | typeof DJI_ATTITUDE_IDS[number];
type MotionId=PropulsionId|typeof MOTION_ESC_ID|typeof MOTION_POSE_ID|typeof MOTION_STATUS_ID;

const scalarFields:Record<PropulsionId,readonly [number,string]> = {
  "power.battery.dji.soc":[0,"%"],"power.battery.dji.voltage":[2," V"],"power.battery.dji.current":[3," A"],
  "power.battery.dji.temperature":[1," °C"],"power.battery.dji.power":[2," W"],
  "motion.velocity.x.measured":[2," m/s"],"motion.velocity.y.measured":[2," m/s"],"motion.yaw_rate.measured":[1," °/s"],
  "motion.wheel.fr.rpm.measured":[1," RPM"],"motion.wheel.fl.rpm.measured":[1," RPM"],
  "motion.wheel.rl.rpm.measured":[1," RPM"],"motion.wheel.rr.rpm.measured":[1," RPM"],
  "motion.dji.imu.acceleration.x":[1," m/s²"],"motion.dji.imu.acceleration.y":[1," m/s²"],"motion.dji.imu.acceleration.z":[1," m/s²"],
  "motion.dji.imu.angular_velocity.x":[1," °/s"],"motion.dji.imu.angular_velocity.y":[1," °/s"],"motion.dji.imu.angular_velocity.z":[1," °/s"],
  "motion.dji.attitude.roll":[1,"°"],"motion.dji.attitude.pitch":[1,"°"],"motion.dji.attitude.yaw":[1,"°"]
};
function motionRecord(id:MotionId,row:DataRecord|null|undefined) {
  const battery=id.startsWith("power.battery.dji."),imu=id.startsWith("motion.dji.");
  const producer="motion.propulsion."+(battery?"battery":imu?"imu":id===MOTION_STATUS_ID?"diagnostics":"velocity");
  const provenance=(battery&&id!=="power.battery.dji.power")||imu||id===MOTION_ESC_ID||id===MOTION_STATUS_ID?"REPORTED":"CALCULATED";
  return row?.id===id&&row.source==="LIVE"&&row.producer===producer&&(row.validity!=="VALID"||row.provenance===provenance)?row:null;
}
export function unsignedZeroText(n:number,decimals:number) {
  const rounded=n.toFixed(decimals);
  return Number(rounded)===0?rounded.replace(/^-/,""):rounded;
}
export function propulsionNumber(id:PropulsionId,row:DataRecord|null|undefined):number|null {
  const r=motionRecord(id,row),n=r?.value;
  return r?.validity==="VALID"&&typeof n==="number"&&Number.isFinite(n)&&
    (id!==DJI_BATTERY_IDS[0]||(n>=0&&n<=100))?n:null;
}
export function propulsionText(id:PropulsionId,row:DataRecord|null|undefined,showUnit=true):string {
  const r=motionRecord(id,row);
  // Invalid/unavailable samples never contribute numerical data.
  if(r&&r.validity!=="VALID")return "— · "+r.validity;
  const n=propulsionNumber(id,row);
  if(n===null)return "—";
  const [decimals,unit]=scalarFields[id];
  // Presentation only; retain raw measurements in SDH and safety logic.
  const display=WHEEL_RPM_IDS.some(w=>w===id)&&Math.abs(n)<1?0:n;
  return unsignedZeroText(display,decimals)+(showUnit?unit:"");
}
function objectValue(value:unknown):Readonly<Record<string,unknown>>|null {
  return value!==null&&typeof value==="object"&&!Array.isArray(value)?value as Readonly<Record<string,unknown>>:null;
}
function motionObject(id:MotionId,row:DataRecord|null|undefined) {
  const r=motionRecord(id,row);
  return r?.validity==="VALID"?objectValue(r.value):null;
}
const integer=(n:unknown,min:number,max:number):n is number=>typeof n==="number"&&Number.isSafeInteger(n)&&n>=min&&n<=max;
export function wheelPresentation(wheel:typeof WHEEL_NAMES[number],row:DataRecord|null|undefined,raw:DataRecord|null|undefined) {
  const id=WHEEL_RPM_IDS[WHEEL_NAMES.indexOf(wheel)],rpm=propulsionNumber(id,row);
  const esc=objectValue(motionObject(MOTION_ESC_ID,raw)?.[wheel]);
  const details=esc&&integer(esc.rpm_raw,-32768,32767)&&integer(esc.angle_counts,0,32767)&&
    integer(esc.device_stamp,0,4294967295)&&integer(esc.state_raw,0,255)?
    {rpm:esc.rpm_raw,angle:esc.angle_counts,stamp:esc.device_stamp,state:esc.state_raw}:null;
  const displayed=rpm===null?null:Math.abs(rpm)<1?0:Number(unsignedZeroText(rpm,1));
  return {text:propulsionText(id,row),direction:displayed===null?"NO FEEDBACK":displayed>0?"FORWARD":displayed<0?"REVERSE":"ZERO RPM",details};
}
export function encoderPose(row:DataRecord|null|undefined) {
  const v=motionObject(MOTION_POSE_ID,row);
  const {x_m:x,y_m:y,yaw_rad:yaw}=v??{};
  return typeof x==="number"&&Number.isFinite(x)&&typeof y==="number"&&Number.isFinite(y)&&
    typeof yaw==="number"&&Number.isFinite(yaw)?{x,y,yaw}:null;
}
const PHASES=["OFFLINE","WAITING_FEEDBACK","STOPPING","IDLE","ENABLING","ARMED","FAULT","CLOSED"];
const FAULTS=["NONE","TRANSPORT","FEEDBACK","DEADLINE","ADMISSION","STOP_TIMEOUT"];
export function motionDiagnostics(row:DataRecord|null|undefined) {
  const v=motionObject(MOTION_STATUS_ID,row);
  if(!v||typeof v.phase!=="string"||!PHASES.includes(v.phase)||typeof v.fault!=="string"||!FAULTS.includes(v.fault)||
    typeof v.running!=="boolean"||typeof v.feedback_ready!=="boolean"||typeof v.esc_fresh!=="boolean"||
    typeof v.encoder_valid!=="boolean"||typeof v.stop_observed!=="boolean")return null;
  const transport=objectValue(v.transport);
  const counter=(name:string)=>{const n=transport?.[name];return integer(n,0,Number.MAX_SAFE_INTEGER)?n:null;};
  return {phase:v.phase,fault:v.fault,running:v.running,feedback:v.feedback_ready,esc:v.esc_fresh,
    encoder:v.encoder_valid,stop:v.stop_observed&&v.esc_fresh&&v.encoder_valid,
    controlReady:v.control_ready===true,stopDispatched:v.stop_dispatched===true,faultRearmReady:v.fault_rearm_ready===true,
    txFailures:counter("tx_failures"),rxErrors:counter("rx_read_errors"),crcErrors:counter("invalid_crc"),
    rxOverflows:counter("rx_overflows"),txOverflows:counter("tx_overflows"),expired:counter("tx_expired")};
}

export function batteryTone(soc:number|null):"gray"|"green"|"orange"|"red" {
  if(soc===null||!Number.isFinite(soc)||soc<0||soc>100)return "gray";
  return soc>=40?"green":soc>=20?"orange":"red";
}

export function djiBatteryPresentation(row:DataRecord|null|undefined) {
  const text=propulsionText(DJI_BATTERY_IDS[0],row);
  // A valid 0% is a depleted battery, not a missing reading.
  const soc=text.endsWith("%")?row!.value as number:null;
  return {soc,tone:batteryTone(soc),text,charge:soc===null?"—":text};
}

export function mainSpeedPresentation(row:DataRecord|null|undefined) {
  const text=propulsionText(MOTION_VELOCITY_IDS[0],row);
  return text.startsWith("—")?{value:"—",status:text==="—"?"NO DATA":text.slice(4)}:
    {value:text,status:""};
}

export const CAMERA_STATUS_IDS = ["camera.cam01.status","camera.cam02.status","camera.cam03.status","camera.cam04.status","camera.cam05.status"] as const;
export type CameraAvailability = "UNKNOWN"|"PARTIAL"|"READY"|"UNAVAILABLE";
export function cameraAvailability(records:Readonly<Record<string,DataRecord|null>>,ids:readonly string[],synchronized:boolean){
  let ready=0,known=0,fault=0;
  if(synchronized)for(const id of ids){
    const row=records[id];
    if(row?.source!=="LIVE"||row.validity!=="VALID"||row.provenance!=="REPORTED")continue;
    const value=row.value;
    if(!value||typeof value!=="object"||Array.isArray(value))continue;
    const v=value as Record<string,unknown>;
    if(typeof v.owns_device!=="boolean"||typeof v.state!=="string")continue;
    known++;
    if(v.owns_device&&v.state==="READY")ready++;
    else if(v.error_code||v.state==="FAILED")fault++;
  }
  const state:CameraAvailability=ready===ids.length?"READY":ready>0?"PARTIAL":known>0?"UNAVAILABLE":"UNKNOWN";
  return {state,ready:known?ready:null,known,fault,detail:ready+" of "+ids.length+" cameras READY; "+known+" confirmed observations"};
}

export type FieldQuality = Validity;
export function quality(r: DataRecord|null|undefined): FieldQuality {
  return r?.source==="LIVE" ? r.validity : "UNINITIALIZED";
}
export function usable(r: DataRecord|null|undefined): boolean {
  return r?.source==="LIVE" && (r.validity==="VALID"||r.validity==="STALE"||r.validity==="SIGNAL_LOST");
}
export function liveValue(r: DataRecord|null|undefined) {
  return usable(r) ? r!.value : null;
}
export function liveNumber(r: DataRecord|null|undefined): number|null {
  const v=liveValue(r);return typeof v==="number"&&Number.isFinite(v)?v:null;
}
export function liveString(r: DataRecord|null|undefined): string|null {
  const v=liveValue(r);return typeof v==="string"?v:null;
}
export function fieldText(value:string, q:FieldQuality):string {
  return q==="VALID" ? value : value+" · "+q;
}
export function combinedQuality(...records:(DataRecord|null|undefined)[]):FieldQuality {
  const states=records.map(quality);
  for(const q of ["SIGNAL_LOST","INVALID","UNAVAILABLE","UNKNOWN","UNINITIALIZED","STALE"] as const)
    if(states.includes(q))return q;
  return "VALID";
}
export function groupLabel(view:LiveGroupView):string {
  if(view.status==="AUTH_REQUIRED")return "AUTH REQUIRED";
  const records=Object.values(view.records).filter(r=>r?.source==="LIVE");
  if(records.some(r=>r?.validity==="SIGNAL_LOST"))return "SIGNAL_LOST · last sample";
  if(records.some(r=>r?.validity==="STALE"))return "STALE · last sample";
  if(view.status==="READY"&&records.some(r=>r?.validity==="VALID"))
    return Object.values(view.records).every(r=>quality(r)==="VALID")?"LIVE · OS":"PARTIAL · OS";
  if(records.some(r=>r?.validity==="INVALID"))return "INVALID · OS";
  if (records.length) return "UNKNOWN · OS";
  // Keep the last sync failure visible during its bounded retry, avoiding a
  // misleading alternating WAITING/UNAVAILABLE label before synchronization.
  if (view.syncFailure) return "UNAVAILABLE · "+view.syncFailure.stage+" ("+view.syncFailure.kind+")";
  return view.status==="UNAVAILABLE"?"UNAVAILABLE":"WAITING FOR DATA";
}
export function groupReceivedTime(view:LiveGroupView):string|null {
  // Receipt time from backend, not a physical measurement timestamp.
  const times=Object.values(view.records).map(r=>r?.source==="LIVE"?r.received_time:null).filter((t):t is string=>typeof t==="string");
  return times.length?times.reduce((oldest,t)=>Date.parse(t)<Date.parse(oldest)?t:oldest):null;
}
// These are observed application paths, not process health or readiness.
export function webSessionLabel(session:SessionSnapshot):string {
  if(session.state==="AUTHENTICATED"||session.state==="AUTH_REQUIRED"||session.state==="LOCAL_PREVIEW")
    return "Session endpoint reachable";
  return session.state==="CHECKING"?"Checking session":"Session endpoint unavailable";
}
export function authorityLabel(session:SessionSnapshot,control:ControlSnapshot):string {
  if(session.role==="OBSERVER")return "Not exposed to Observer";
  if(!session.confirmedAccess||session.logoutRequested)return "Unavailable";
  if(control.connected&&control.view&&!control.lost&&!control.failure)return "Logical authority observed";
  return control.failure?"Unavailable · "+control.failure:"Not confirmed";
}
export function liveObject(r:DataRecord|null|undefined):Readonly<Record<string,unknown>>|null {
  const v=liveValue(r);return v!==null&&typeof v==="object"&&!Array.isArray(v)?v as Readonly<Record<string,unknown>>:null;
}
export type InterfaceInfo={name:string;state:string|null;ipv4:string|null;wireless:boolean};
export function interfaces(r:DataRecord|null|undefined):InterfaceInfo[] {
  const v=liveObject(r)?.interfaces;
  if(!Array.isArray(v))return [];
  return v.filter((i):i is InterfaceInfo=>i!==null&&typeof i==="object"&&typeof i.name==="string"&&
    typeof i.wireless==="boolean"&&(i.state===null||typeof i.state==="string")&&(i.ipv4===null||typeof i.ipv4==="string"));
}

export type NetworkProfileName="development"|"standalone"|"office";
type ProfileObservation={active:NetworkProfileName|null;confirmed:NetworkProfileName|null;
  phase:"STABLE"|"PENDING"|"TRANSITION"|"RECOVERY";status_revision:string};
export function profileObservation(r:DataRecord|null|undefined):ProfileObservation|null {
  if(quality(r)!=="VALID"||r?.producer!=="network.management.profile")return null;
  const v=liveObject(r);
  const names=["development","standalone","office"];
  const profile=(value:unknown):value is NetworkProfileName=>typeof value==="string"&&names.includes(value);
  if(!v||Object.keys(v).length!==4)return null;
  const {active,confirmed,phase,status_revision}=v;
  if((confirmed!==null&&!profile(confirmed))||typeof status_revision!=="string"||
     !/^[0-9a-f]{1,16}(?:-[0-9a-f]{1,16}){4}$/.test(status_revision))return null;
  if(phase==="TRANSITION"&&active===null)return {active,confirmed,phase,status_revision};
  if(!profile(active))return null;
  if(phase==="PENDING"||phase==="RECOVERY"||(phase==="STABLE"&&active===confirmed))
    return {active,confirmed,phase,status_revision};
  return null;
}
export function networkProfile(r:DataRecord|null|undefined):{label:string;tone:"blue"|"green"|"yellow"|"gray"} {
  const unknown={label:"Unavailable",tone:"gray"} as const;
  const v=profileObservation(r);
  if(!v)return unknown;
  if(v.phase==="TRANSITION")return {label:"Transition · active unconfirmed",tone:"yellow"};
  const names={development:"Development",standalone:"Standalone",office:"Office"} as const;
  if(v.active===null)return unknown;
  const label=names[v.active];
  if(v.phase==="PENDING")return {label:label+" · Pending confirmation",tone:"yellow"};
  if(v.phase==="RECOVERY")return {label:label+" · Recovery",tone:"yellow"};
  return {label,tone:v.active==="standalone"?"green":"blue"};
}

// Never display cached/TEST safety evidence as current readiness. This first
// contract is deny-only and cannot represent a qualified GREEN state.
export const SAFETY_IDS = ["system.safety.status"] as const;
export function safetyPresentation(record:DataRecord|null|undefined, ready:boolean) {
  const unknown={label:"UNKNOWN",detail:"SSM observation unavailable",tone:"gray",denied:false} as const;
  if(!ready||record?.source!=="LIVE"||record.validity!=="VALID"||record.producer!=="system.safety.monitor")return unknown;
  const v=liveObject(record);
  if(!v||v.health!=="UNKNOWN"||v.physical_execution_allowed!==false||
     !["CURRENT","PARTIAL","UNKNOWN"].includes(String(v.coverage))||
     !["HARDWARE_UNQUALIFIED","OBSERVATIONS_INCOMPLETE","SDH_UNAVAILABLE"].includes(String(v.reason))||
     typeof v.sch_ack!=="boolean")return unknown;
  const reason=v.reason==="HARDWARE_UNQUALIFIED"?"Hardware not qualified":
    v.reason==="OBSERVATIONS_INCOMPLETE"?"OS observations incomplete":"SDH unavailable";
  return {label:"UNKNOWN",detail:reason+" · SCH "+(v.sch_ack?"restriction ACK":"unconfirmed"),tone:"gray",denied:true} as const;
}

// The tray indicates a current restriction separately from SSM health.
// v1 is deny-only and cannot certify green health or a critical fault.
export type SafetyTrayTone = "gray"|"yellow"|"red"|"green";
export type SafetyTrayMark = "question"|"alert"|"check";
export function safetyTrayMark(tone:SafetyTrayTone):SafetyTrayMark {
  return tone==="green"?"check":tone==="gray"?"question":"alert";
}
export function safetyTrayPresentation(record:DataRecord|null|undefined,ready:boolean):{label:string;detail:string;tone:SafetyTrayTone} {
  const current=safetyPresentation(record,ready&&record?.provenance==="CALCULATED");
  if(!current.denied)return {label:"UNKNOWN",detail:current.detail,tone:"gray"};
  const acknowledged=liveObject(record)?.sch_ack===true;
  return {label:acknowledged?"RESTRICTED":"RESTRICTION UNCONFIRMED",
    detail:current.detail+" · SSM health unknown",tone:"yellow"};
}

// Coverage of the available LIVE observations, not a safety certification.
export type OverviewHealth="OK"|"PARTIAL"|"FAULT"|"UNKNOWN"|"OFFLINE";
export function overviewGroupHealth(view:LiveGroupView,connected:boolean):OverviewHealth {
  if(!connected)return "OFFLINE";
  const records=Object.values(view.records);
  const valid=records.filter(r=>quality(r)==="VALID").length;
  if(records.some(r=>r?.source==="LIVE"&&r.validity==="INVALID"))return "FAULT";
  if(view.status==="READY"&&valid>0)return valid===records.length?"OK":"PARTIAL";
  return records.some(r=>r?.source==="LIVE"&&r.validity==="SIGNAL_LOST")?"OFFLINE":"UNKNOWN";
}
