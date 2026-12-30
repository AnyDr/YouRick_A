// Independent Preview lease transport. No robot commands or State subscriptions.
import {decodeControlMessage,PROTOCOL_VERSION,ProtocolError} from "./stateProtocol";
import {ManualMotion,type MotionPad,type MotionPhase} from "./manualMotion";
type Socket=Pick<WebSocket,"readyState"|"onopen"|"onmessage"|"onerror"|"onclose"|"send"|"close"|"bufferedAmount">;
export type ControlView=Readonly<{state:"FREE"|"HELD"|"INHIBITED"|"TRANSFER_PENDING"|"RESERVED";generation:string;
  lease_id:string|null;owner_role:"INSPECTOR"|"DEVELOPER"|null;owned:boolean;link_warning:boolean;
  reason:string;protection_active:boolean;accepted:boolean;hardware_dispatch:false;
  reserved_role:"INSPECTOR"|"DEVELOPER"|null;reservation_seconds:number|null;power_available?:boolean;power_block_reason?:string;power_operation?:PowerResult|null;motion_speed?:MotionSpeedProfile}>;
export type ControlAction=Readonly<{kind:"take"|"release";phase:"pending"|"confirmed"|"denied"|"unconfirmed"}>;
export type ControlFailure="TRANSPORT"|"TIMEOUT"|"PROTOCOL"|"UNSUPPORTED_VERSION"|"SESSION_OR_STREAM_FENCE"|"AUTHORITY_UNAVAILABLE";
const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const captureStates=["QUEUED","DISPATCHED","PREPARING","EXECUTING","COMPLETED","REJECTED","EXPIRED","FAILED","CANCELLED","UNCERTAIN","OUTCOME_UNKNOWN","NOT_FOUND","SENDING"] as const;
export type CaptureCamera="CAM01"|"CAM02"|"CAM03"|"CAM04"|"CAM05";
export type CapturePreset=Readonly<{preset_id:string;preset_revision:number;label?:string;camera_ids:readonly CaptureCamera[];resolution:readonly number[];exposure_us:number;analogue_gain:number;colour_gains:readonly number[]|null}>;
export type CaptureResult=Readonly<{request_id:string;camera_id?:CaptureCamera;state:typeof captureStates[number];error_code?:string|null;reason?:string;original_media_id?:string;confirmation_ms?:number;started_at_ms?:number}>;
export const captureSettled=(v:CaptureResult|null|undefined)=>!!v&&["COMPLETED","REJECTED","EXPIRED","FAILED","CANCELLED"].includes(v.state);
function parseCapture(p:Record<string,unknown>,rid:string):CaptureResult{
  if(p.namespace!=="LIVE"||p.request_id!==rid||!captureStates.includes(p.state as CaptureResult["state"])||p.state==="SENDING")throw Error("Invalid capture receipt");
  const receipt=p.receipt as Record<string,unknown>|undefined;
  if(p.state==="COMPLETED"&&(!receipt||typeof receipt.original_media_id!=="string"||!uuid.test(receipt.original_media_id)||typeof receipt.metadata_media_id!=="string"||!uuid.test(receipt.metadata_media_id)))throw Error("Missing durable receipt");
  return {request_id:rid,state:p.state as CaptureResult["state"],error_code:typeof p.error_code==="string"?p.error_code:null,reason:typeof p.reason==="string"?p.reason:undefined,...(p.state==="COMPLETED"?{original_media_id:String(receipt!.original_media_id)}:{})};
}
export type PowerAction="shutdown"|"reboot";
export type PowerResult=Readonly<{request_id:string;action:"SHUTDOWN"|"REBOOT";state:"SENDING"|"PREPARING"|"EXECUTING"|"COMPLETED"|"FAILED"|"UNCERTAIN"|"OUTCOME_UNKNOWN"|"REJECTED";reason:string}>;
const powerTerminal=(v:PowerResult)=>["COMPLETED","FAILED","UNCERTAIN","REJECTED"].includes(v.state);
function parsePower(raw:unknown):PowerResult{
  const p=raw as Record<string,unknown>;
  if(!p||p.namespace!=="LIVE"||typeof p.request_id!=="string"||
    !/^([0-9a-f-]{36}):[1-9][0-9]{0,19}:([0-9a-f-]{36})$/.test(p.request_id)||
    !p.request_id.split(":").filter((_,i)=>i!==1).every(v=>uuid.test(v))||
    !["SHUTDOWN","REBOOT"].includes(String(p.action))||
    !["PREPARING","EXECUTING","COMPLETED","FAILED","UNCERTAIN","OUTCOME_UNKNOWN","REJECTED"].includes(String(p.state))||
    typeof p.reason!=="string"||(p.state==="COMPLETED"&&p.reason!=="OS_REQUEST_ACCEPTED"))throw Error("Invalid power receipt");
  return {request_id:p.request_id,action:p.action,state:p.state,reason:p.reason} as PowerResult;
}
export type CaptureGroup=Readonly<{id:string;started_at_ms:number;results:readonly CaptureResult[];settled_ms?:number}>;
const isCamera=(x:unknown):x is CaptureCamera=>typeof x==="string"&&/^CAM0[1-5]$/.test(x);
function parsePresets(raw:unknown):CapturePreset[]{
  if(raw===undefined)return [];
  if(!Array.isArray(raw)||raw.length>16)throw Error("Invalid capture catalog");
  const valid=(x:unknown)=>typeof x==="number"&&Number.isFinite(x)&&x>0;
  const pair=(x:unknown)=>Array.isArray(x)&&x.length===2&&x.every(valid);
  const keys=new Set<string>();
  for(const p of raw){
    if(!p||typeof p.preset_id!=="string"||!p.preset_id||!Number.isInteger(p.preset_revision)||p.preset_revision<1||
      (p.label!==undefined&&(typeof p.label!=="string"||!p.label.length||p.label.length>96))||
      !Array.isArray(p.camera_ids)||p.camera_ids.length>5||!p.camera_ids.every(isCamera)||new Set(p.camera_ids).size!==p.camera_ids.length||
      !pair(p.resolution)||!p.resolution.every(Number.isInteger)||!Number.isInteger(p.exposure_us)||!valid(p.exposure_us)||!valid(p.analogue_gain)||(p.colour_gains!==null&&!pair(p.colour_gains)))throw Error("Invalid capture preset");
    const key=p.preset_id+"@"+p.preset_revision;if(keys.has(key))throw Error("Duplicate capture preset");keys.add(key);
  }
  return raw as CapturePreset[];
}
export type ConfigurationResult=Readonly<{request_id:string;state:typeof captureStates[number];reason:string;
  active?:{preset_id:string;preset_revision:number;revision:number}}>;
export const configurationSettled=(v:ConfigurationResult|null|undefined)=>!!v&&(
  ["COMPLETED","REJECTED","EXPIRED","FAILED","CANCELLED","NOT_FOUND"].includes(v.state)||
  v.state==="OUTCOME_UNKNOWN"&&v.reason==="GENERATION_CHANGED");
function parseConfiguration(p:Record<string,unknown>,rid:string):ConfigurationResult{
  if(p.request_id!==rid||!captureStates.includes(p.state as ConfigurationResult["state"])||
       p.state==="SENDING"||typeof p.reason!=="string")throw Error("Invalid configuration receipt");
  const a=p.active as ConfigurationResult["active"];
  if((p.state==="COMPLETED"&&!a)||(a&&(typeof a.preset_id!=="string"||
       !Number.isSafeInteger(a.preset_revision)||a.preset_revision<1||!Number.isSafeInteger(a.revision)||a.revision<1)))
    throw Error("Invalid configuration readback");
  return {request_id:rid,state:p.state as ConfigurationResult["state"],reason:p.reason,...(a?{active:a}:{})};
}
export type MotionFaultResetResult=Readonly<{request_id:string;
  phase:"SENDING"|"ADMITTED"|"REJECTED"|"UNCONFIRMED";code:string}>;
export type MotionSpeedProfile=Readonly<{revision:number;selected_percent:number;options_percent:readonly number[];wheel_ceiling_rpm:number}>;
export type MotionSpeedResult=Readonly<{request_id:string;revision:number;percent:number;
  phase:"SENDING"|"AWAITING_READBACK"|"CONFIRMED"|"REJECTED"|"UNCONFIRMED";code:string}>;
export const motionSpeedPending=(r:MotionSpeedResult|null|undefined)=>r?.phase==="SENDING"||r?.phase==="AWAITING_READBACK";
export function formatMotionSpeed(percent:number){return percent+"%";}
function parseMotionSpeed(raw:unknown):MotionSpeedProfile{
  const p=raw as Record<string,unknown>;
  const options=[25,50,75,100];
  if(!p||typeof p.revision!=="number"||!Number.isSafeInteger(p.revision)||p.revision<1||
      !Array.isArray(p.options_percent)||p.options_percent.length!==options.length||
      !p.options_percent.every((x,i)=>x===options[i])||
      typeof p.selected_percent!=="number"||!options.includes(p.selected_percent)||p.wheel_ceiling_rpm!==950)
    throw Error("Invalid Motion speed profile");
  return Object.freeze({revision:p.revision,selected_percent:p.selected_percent,
    options_percent:Object.freeze([...p.options_percent]),wheel_ceiling_rpm:p.wheel_ceiling_rpm});
}
export type ControlSnapshot=Readonly<{view:ControlView|null;busy:boolean;connected:boolean;stream:string|null;action:ControlAction|null;lost:boolean;failure:ControlFailure|null;capture?:CaptureResult|null;captureGroup?:CaptureGroup|null;capturePresets?:readonly CapturePreset[];captureError?:string|null;power?:PowerResult|null;configuration?:ConfigurationResult|null;motionTest?:boolean;motionSpeedResult?:MotionSpeedResult|null;motionFaultReset?:MotionFaultResetResult|null}>;
const validId=(x:unknown):x is string=>typeof x==="string"&&/^[0-9a-f]{32}$/.test(x);
function parseView(p:Record<string,unknown>):ControlView {
  if(!["FREE","HELD","INHIBITED","TRANSFER_PENDING","RESERVED"].includes(String(p.state))||!validId(p.generation)||
    !(p.lease_id===null||validId(p.lease_id))||!(p.owner_role===null||p.owner_role==="INSPECTOR"||p.owner_role==="DEVELOPER")||
    typeof p.owned!=="boolean"||p.owned!==(p.lease_id!==null)||typeof p.link_warning!=="boolean"||
    typeof p.protection_active!=="boolean"||typeof p.accepted!=="boolean"||typeof p.reason!=="string"||
    !(p.reserved_role===null||p.reserved_role==="INSPECTOR"||p.reserved_role==="DEVELOPER")||
    !(p.reservation_seconds===null||(typeof p.reservation_seconds==="number"&&Number.isInteger(p.reservation_seconds)&&p.reservation_seconds>=0&&p.reservation_seconds<=180))||
    (p.state==="RESERVED")!==(p.reserved_role!==null)||(p.state==="RESERVED")!==(p.reservation_seconds!==null)||
    p.hardware_dispatch!==false||(p.state==="HELD")!==(p.owner_role!==null)||(p.owned&&p.state!=="HELD"))
    throw Error("Invalid Control projection");
  if(p.power_available!==undefined&&(typeof p.power_available!=="boolean"||typeof p.power_block_reason!=="string"))
    throw Error("Invalid Power availability");
  return Object.freeze({...p,...(p.power_operation?{power_operation:parsePower(p.power_operation)}:{}),
    ...(p.motion_speed!==undefined?{motion_speed:parseMotionSpeed(p.motion_speed)}:{})}) as ControlView;
}
type Options={origin:string;onChange:()=>void;createSocket?:(url:string)=>Socket;
  schedule?:(cb:()=>void,ms:number)=>ReturnType<typeof setTimeout>;cancel?:(id:ReturnType<typeof setTimeout>)=>void;now?:()=>number};
function captureNonce():string{
  const c=globalThis.crypto;
  if(typeof c?.randomUUID==="function")return c.randomUUID();
  const b=c.getRandomValues(new Uint8Array(16));
  b[6]=(b[6]&15)|64;b[8]=(b[8]&63)|128;
  const h=Array.from(b,v=>v.toString(16).padStart(2,"0")).join("");
  return h.slice(0,8)+"-"+h.slice(8,12)+"-"+h.slice(12,16)+"-"+h.slice(16,20)+"-"+h.slice(20);
}
export class ControlChannel{
  #power:PowerResult|null=null;
  #configuration:ConfigurationResult|null=null;#configurationSync=false;
  #captureError:string|null=null;
  #capture:CaptureResult|null=null;#group:CaptureGroup|null=null;#presets:CapturePreset[]=[];#captureStarted:number|null=null;#captureSync=false;#clock:{generation:string;ns:bigint;at:number}|null=null;
  #options:Options;#stateStream:string|null=null;#socket:Socket|null=null;#stream:string|null=null;#seq=0;#heartbeat=0;
  #queued:{type:"control.take"|"control.release";payload:Record<string,unknown>;generation:string}|null=null;#actionPending=false;#result:ControlAction|null=null;#lost=false;#failure:ControlFailure|null=null;
  #timer:ReturnType<typeof setTimeout>|null=null;#timerTag:object|null=null;#view:ControlView|null=null;#busy=false;
  #liveness:ReturnType<typeof setTimeout>|null=null;#livenessTag:object|null=null;#livenessDeadline=0;#requestDeadline=0;
  #countdown:ReturnType<typeof setTimeout>|null=null;#reservationDeadline:number|null=null;
  #motionTest=false;
  #speed:MotionSpeedResult|null=null;
  #speedTimer:ReturnType<typeof setTimeout>|null=null;
  #reset:MotionFaultResetResult|null=null;
  #resetTimer:ReturnType<typeof setTimeout>|null=null;
  #motion:ManualMotion;
  constructor(options:Options){
    this.#options=options;
    this.#motion=new ManualMotion({context:()=>{
      const v=this.#view;
      return (this.#motionTest||!!this.#clock&&!!v?.motion_speed?.selected_percent)&&
        !motionSpeedPending(this.#speed)&&this.#reset?.phase!=="SENDING"&&v?.owned&&v.lease_id&&!v.link_warning&&!v.protection_active&&
        this.#now()<this.#livenessDeadline?{generation:v.generation,lease_id:v.lease_id}:null;
    },send:(type,payload)=>{
      // No unbounded motion backlog on a congested WSS. RELEASE is not
      // paced with AXES; if even the bounded send cannot be attempted,
      // retire the pair and leave the native expiry independent.
      if((this.#socket?.bufferedAmount??0)>8192){this.#retry("TRANSPORT");return false;}
      return this.#captureSend(type,payload);
    },
      canSample:()=>!!this.#socket&&!(this.#socket.bufferedAmount??0),
      now:()=>this.#now(),
      schedule:(cb,ms)=>(options.schedule??setTimeout)(cb,ms),
      cancel:id=>(options.cancel??clearTimeout)(id),nonce:captureNonce});
  }
  motionInput(pad:MotionPad,phase:MotionPhase,x=0,y=0){this.#motion.input(pad,phase,x,y);}

  #now(){return (this.#options.now??(()=>performance.now()))();}
  get snapshot():ControlSnapshot{
    if(this.#view&&this.#now()>=this.#livenessDeadline)
      return {view:null,busy:this.#busy,connected:false,stream:this.#stateStream,action:this.#result,lost:true,failure:"TIMEOUT",capture:this.#capture,captureGroup:this.#group,capturePresets:this.#presets,captureError:this.#captureError,power:this.#power,configuration:this.#configuration,motionTest:false,motionSpeedResult:this.#speed,motionFaultReset:this.#reset};
    const view=this.#view&&this.#reservationDeadline!==null?
    {...this.#view,reservation_seconds:Math.max(0,Math.ceil((this.#reservationDeadline-this.#now())/1000))}:this.#view;
    return {view,busy:this.#busy,connected:this.#view!==null,stream:this.#stateStream,action:this.#result,lost:this.#lost,failure:this.#failure,capture:this.#capture,captureGroup:this.#group,capturePresets:this.#presets,captureError:this.#captureError,power:this.#power,configuration:this.#configuration,motionTest:this.#motionTest,motionSpeedResult:this.#speed,motionFaultReset:this.#reset};}
  #emit(){this.#options.onChange();}
  #captureClock(p:Record<string,unknown>){
    const c=p.capture_clock as Record<string,unknown>|undefined;
    if(!c){this.#clock=null;return;}
    if(typeof c.sch_generation!=="string"||!uuid.test(c.sch_generation)||typeof c.monotonic_ns!=="string"||!/^[1-9][0-9]{0,19}$/.test(c.monotonic_ns))throw Error("Invalid capture clock");
    this.#clock={generation:c.sch_generation,ns:BigInt(c.monotonic_ns),at:this.#now()};
  }
  #captureSend(type:string,payload:Record<string,unknown>){
    if(!this.#socket||this.#socket.readyState!==1||!this.#stream)return false;
    try{this.#socket.send(JSON.stringify({version:PROTOCOL_VERSION,type,stream_id:this.#stream,payload}));return true;}
    catch{this.#retry("TRANSPORT");return false;}
  }
  #captureContext(power=false){
    const v=this.#view,c=this.#clock;
    if(!v?.owned||!v.lease_id||v.link_warning||v.protection_active||!c||this.#now()-c.at>2000||
        this.#now()>=this.#livenessDeadline||(!power&&((this.#capture&&!captureSettled(this.#capture))||
        this.#group?.results.some(r=>!captureSettled(r))||
        this.#configuration&&!configurationSettled(this.#configuration))))return null;
    return {generation:v.generation,lease_id:v.lease_id,sch:c.generation,deadline:c.ns+BigInt(Math.floor((this.#now()-c.at+3000)*1e6))};
  }
  #clearSpeedTimer(){if(this.#speedTimer!==null){(this.#options.cancel??clearTimeout)(this.#speedTimer);this.#speedTimer=null;}}
  #finishSpeed(phase:MotionSpeedResult["phase"],code:string){
    if(this.#speed)this.#speed={...this.#speed,phase,code};
    this.#clearSpeedTimer();
  }
  #reconcileSpeed(v:ControlView){
    const r=this.#speed,p=v.motion_speed;
    if(!motionSpeedPending(r)||!r)return;
    if(!v.owned||v.link_warning||v.protection_active||!p||!this.#clock||
        r.request_id.split(":")[0]!==this.#clock.generation||
        (this.#view&&v.generation!==this.#view.generation)){
      this.#finishSpeed("UNCONFIRMED","MOTION_UNCONFIRMED");return;
    }
    if(r.phase==="AWAITING_READBACK"&&p.revision>r.revision){
      const confirmed=p.revision===r.revision+1&&p.selected_percent===r.percent;
      this.#finishSpeed(confirmed?"CONFIRMED":"UNCONFIRMED",
        confirmed?"OK":"MOTION_SPEED_REVISION_CHANGED");
    }
  }
  #finishReset(phase:MotionFaultResetResult["phase"],code:string){
    if(this.#reset)this.#reset={...this.#reset,phase,code};
    if(this.#resetTimer!==null){(this.#options.cancel??clearTimeout)(this.#resetTimer);this.#resetTimer=null;}
  }
  resetMotionFault():boolean{
    const c=this.#captureContext();
    if(!c||!this.#view?.motion_speed||motionSpeedPending(this.#speed)||
        this.#reset?.phase==="SENDING"||this.#motionTest)return false;
    let rid:string;try{rid=c.sch+":"+c.deadline+":"+captureNonce();}catch{return false;}
    this.#motion.invalidate();
    this.#reset={request_id:rid,phase:"SENDING",code:"AWAITING_SCH"};
    this.#resetTimer=(this.#options.schedule??setTimeout)(()=>{
      if(this.#reset?.request_id===rid&&this.#reset.phase==="SENDING"){
        this.#finishReset("UNCONFIRMED","MOTION_UNCONFIRMED");this.#emit();
      }
    },3000);
    this.#emit();
    if(this.#captureSend("control.motion.fault.reset",{request_id:rid,generation:c.generation,
      lease_id:c.lease_id}))return true;
    this.#finishReset("UNCONFIRMED","MOTION_UNCONFIRMED");this.#emit();return false;
  }
  selectMotionSpeed(percent:number,revision:number):boolean{
    const c=this.#captureContext(),p=this.#view?.motion_speed;
    if(!c||!p||motionSpeedPending(this.#speed)||this.#reset?.phase==="SENDING"||revision!==p.revision||
        !p.options_percent.includes(percent))return false;
    if(percent===p.selected_percent){this.#speed=null;this.#emit();return true;} // already confirmed, no mutation
    let rid:string;try{rid=c.sch+":"+c.deadline+":"+captureNonce();}catch{return false;}
    this.#motion.invalidate();
    this.#speed={request_id:rid,revision,percent,phase:"SENDING",code:"AWAITING_SCH"};
    this.#clearSpeedTimer();
    this.#speedTimer=(this.#options.schedule??setTimeout)(()=>{
      if(this.#speed?.request_id===rid&&motionSpeedPending(this.#speed)){
        this.#finishSpeed("UNCONFIRMED","MOTION_UNCONFIRMED");this.#emit();
      }
    },3000);
    this.#emit();
    if(this.#captureSend("control.motion.speed.select",{request_id:rid,generation:c.generation,
      lease_id:c.lease_id,expected_revision:revision,max_speed_percent:percent}))return true;
    this.#finishSpeed("UNCONFIRMED","MOTION_UNCONFIRMED");this.#emit();return false;
  }
  selectPreset(preset:CapturePreset,expected_revision:number):boolean{
    const c=this.#captureContext();
    if(!c||!Number.isSafeInteger(expected_revision)||expected_revision<1||
      !this.#presets.some(p=>p.preset_id===preset.preset_id&&p.preset_revision===preset.preset_revision))return false;
    let rid:string;
    try{rid=c.sch+":"+c.deadline+":"+captureNonce();}catch{return false;}
    this.#configuration={request_id:rid,state:"SENDING",reason:"AWAITING_SCH"};
    this.#emit();
    if(this.#captureSend("control.configuration.select",{request_id:rid,generation:c.generation,
      lease_id:c.lease_id,preset_id:preset.preset_id,preset_revision:preset.preset_revision,expected_revision}))return true;
    this.#configuration={request_id:rid,state:"OUTCOME_UNKNOWN",reason:"SCH_UNCONFIRMED"};
    this.#configurationSync=true;this.#emit();return false;
  }
  requestPower(action:PowerAction):string|null{
    const c=this.#captureContext(true),v=this.#view;
    if(!c||!v?.power_available||v.power_block_reason!==""||
      (this.#power&&!powerTerminal(this.#power)))return null;
    const rid=c.sch+":"+c.deadline+":"+crypto.randomUUID(),wireAction=action==="shutdown"?"SHUTDOWN":"REBOOT";
    this.#power={request_id:rid,action:wireAction,state:"SENDING",reason:"AWAITING_SCH"};
    this.#emit();
    if(!this.#captureSend("control.power",{request_id:rid,generation:c.generation,lease_id:c.lease_id,action:wireAction})){
      if(this.#power)this.#power={...this.#power,state:"OUTCOME_UNKNOWN",reason:"SCH_UNCONFIRMED"};this.#emit();
    }
    return rid; // Even a lost send is never retried automatically.
  }
  clearPower(){this.#power=null;this.#emit();}
  #applyPower(p:PowerResult){
    if(!this.#power||this.#power.request_id!==p.request_id)return;
    if(this.#power.action!==p.action)throw Error("Power action mismatch");
    if(powerTerminal(this.#power))return;
    if(this.#power.state==="EXECUTING"&&p.state==="PREPARING")return;
    this.#power=p;
  }
  #captureRefused(reason:string):false{this.#captureError=reason;this.#emit();return false;}
  #captureContextError():string{
    const v=this.#view,c=this.#clock;
    if(!v?.owned||!v.lease_id)return "Control Ownership unavailable";
    if(v.link_warning||v.protection_active)return "Control restricted";
    if(this.#now()>=this.#livenessDeadline)return "Control connection expired";
    if(!c||this.#now()-c.at>2000)return "SCH clock unavailable or stale";
    return "Previous capture outcome unconfirmed";
  }
  capture(camera_id:CaptureCamera="CAM01",preset?:CapturePreset):boolean{
    const c=this.#captureContext();
    if(!c)return this.#captureRefused(this.#captureContextError());
    if(!isCamera(camera_id)||!preset||(!this.#presets.some(p=>p.preset_id===preset.preset_id&&p.preset_revision===preset.preset_revision&&p.camera_ids.includes(camera_id))))return this.#captureRefused("Preset not qualified for camera");
    let nonce:string;
    try{nonce=captureNonce();}catch{return this.#captureRefused("Secure request identity unavailable");}
    const request_id=c.sch+":"+c.deadline+":"+nonce;
    this.#captureError=null;this.#group=null;this.#captureStarted=this.#now();this.#capture={request_id,camera_id,state:"SENDING",started_at_ms:this.#captureStarted};this.#emit();
    if(this.#captureSend("control.request",{command_id:"camera.capture",request_id,generation:c.generation,
       lease_id:c.lease_id,camera_id,preset_id:preset.preset_id,preset_revision:preset.preset_revision}))return true;
    this.#capture={...this.#capture,state:"OUTCOME_UNKNOWN"};this.#captureSync=true;this.#emit();return false;
  }
  captureGroup(cameras:readonly CaptureCamera[],preset:CapturePreset):boolean{
    const c=this.#captureContext();
    if(!c)return this.#captureRefused(this.#captureContextError());
    if(cameras.length<1||cameras.length>5||!cameras.every(isCamera)||new Set(cameras).size!==cameras.length||
       !this.#presets.some(p=>p.preset_id===preset.preset_id&&p.preset_revision===preset.preset_revision&&p.camera_ids.length>0))return this.#captureRefused("Invalid targets or unqualified preset");
    // All five targets keep their own immutable Request ID and one deadline.
    // SCH independently accepts or rejects each target.
    let id:string;
    try{id=captureNonce().slice(0,-2)+"00";}catch{return this.#captureRefused("Secure request identity unavailable");}
    const started=this.#now();
    const targets=cameras.map(camera_id=>({camera_id,request_id:c.sch+":"+c.deadline+":"+id.slice(0,-2)+camera_id.slice(-2),
      preset_id:preset.preset_id,preset_revision:preset.preset_revision}));
    this.#captureError=null;this.#capture=null;this.#captureStarted=started;
    this.#group={id,started_at_ms:started,results:targets.map(t=>({request_id:t.request_id,camera_id:t.camera_id,state:"SENDING",started_at_ms:started}))};
    this.#emit();
    if(this.#captureSend("control.capture.group",{generation:c.generation,lease_id:c.lease_id,group_id:id,targets}))return true;
    this.#group={...this.#group,results:this.#group.results.map(r=>({...r,state:"OUTCOME_UNKNOWN"}))};this.#captureSync=true;this.#emit();return false;
  }
  clearCapture(){this.#configuration=null;this.#configurationSync=false;this.#captureError=null;this.#captureStarted=null;this.#capture=null;this.#group=null;this.#captureSync=false;this.#emit();}

  #cancel(){this.#timerTag=null;if(this.#timer!==null){(this.#options.cancel??clearTimeout)(this.#timer);this.#timer=null;}}
  #arm(ms:number,cb:()=>void){this.#cancel();const tag={};this.#timerTag=tag;
    this.#timer=(this.#options.schedule??setTimeout)(()=>{if(this.#timerTag!==tag)return;this.#timer=null;this.#timerTag=null;cb();},ms);}
  #clearLiveness(){this.#livenessDeadline=0;this.#livenessTag=null;if(this.#liveness!==null){(this.#options.cancel??clearTimeout)(this.#liveness);this.#liveness=null;}}
  #fresh(){this.#clearLiveness();this.#livenessDeadline=this.#now()+3000;const tag={};this.#livenessTag=tag;
    this.#liveness=(this.#options.schedule??setTimeout)(()=>{if(this.#livenessTag===tag)this.#retry("TIMEOUT");},3000);}
  #clearCountdown(){if(this.#countdown!==null){(this.#options.cancel??clearTimeout)(this.#countdown);this.#countdown=null;}this.#reservationDeadline=null;}
  #count(){if(this.#reservationDeadline===null)return;
    const remaining=this.#reservationDeadline-this.#now();if(remaining<=0)return;
    this.#countdown=(this.#options.schedule??setTimeout)(()=>{this.#countdown=null;this.#emit();this.#count();},remaining%1000||1000);}
  #apply(v:ControlView){
    const same=v.generation===this.#view?.generation;
    if(!same)this.#heartbeat=0;
    if(v.reservation_seconds===null)this.#clearCountdown();
    else{
      const deadline=this.#now()+v.reservation_seconds*1000;
      const previous=same?this.#reservationDeadline:null;
      this.#clearCountdown();this.#reservationDeadline=previous===null?deadline:Math.min(previous,deadline);
      this.#count();
    }
    if(v.power_operation)this.#applyPower(v.power_operation);
    if(this.#power&&!powerTerminal(this.#power)&&this.#clock&&this.#power.request_id.split(":")[0]!==this.#clock.generation)
      this.#power={...this.#power,state:"OUTCOME_UNKNOWN",reason:"GENERATION_CHANGED"};
    if(!this.#motionTest&&this.#view?.motion_speed?.revision!==v.motion_speed?.revision)
      this.#motion.invalidate();
    if(this.#reset?.phase==="SENDING"&&(!same||v.lease_id!==this.#view?.lease_id||
        !v.owned||v.link_warning||v.protection_active||!this.#clock||
        this.#reset.request_id.split(":")[0]!==this.#clock.generation))
      this.#finishReset("UNCONFIRMED","MOTION_UNCONFIRMED");
    this.#reconcileSpeed(v);this.#view=v;this.#motion.reconcile();
  }
  #scheduleOwner(){this.#cancel();if(this.#view?.owned&&this.#view.lease_id)this.#arm(500,()=>this.#tick());}
  start(stateStream:string){if(this.#stateStream===stateStream)return;this.stop();this.#stateStream=stateStream;this.#connect();}
  stop(){this.#stateStream=null;this.#result=null;this.#lost=false;this.#failure=null;this.#disconnect();}
  #disconnect(code?:number){
    this.#motion.invalidate();this.#motionTest=false;
    if(this.#reset?.phase==="SENDING")this.#finishReset("UNCONFIRMED","MOTION_UNCONFIRMED");
    if(motionSpeedPending(this.#speed))this.#finishSpeed("UNCONFIRMED","MOTION_UNCONFIRMED");
    else this.#clearSpeedTimer();
    this.#clock=null;this.#presets=[];
    if(this.#configuration&&!configurationSettled(this.#configuration)){
      this.#configuration={...this.#configuration,state:"OUTCOME_UNKNOWN",reason:"SCH_UNCONFIRMED"};this.#configurationSync=true;
    }
    if(this.#power&&!powerTerminal(this.#power))this.#power={...this.#power,state:"OUTCOME_UNKNOWN",reason:"SCH_UNCONFIRMED"};
    if(this.#group?.results.some(r=>!captureSettled(r))){this.#group={...this.#group,results:this.#group.results.map(r=>captureSettled(r)?r:{...r,state:"OUTCOME_UNKNOWN"})};this.#captureSync=true;}
    if(this.#capture&&!captureSettled(this.#capture)){this.#capture={...this.#capture,state:"OUTCOME_UNKNOWN"};this.#captureSync=true;}
    if(this.#result?.phase==="pending")this.#result={...this.#result,phase:"unconfirmed"};
    this.#cancel();this.#clearLiveness();this.#clearCountdown();const socket=this.#socket;this.#socket=null;this.#stream=null;this.#seq=0;this.#heartbeat=0;this.#view=null;this.#busy=false;this.#requestDeadline=0;this.#queued=null;this.#actionPending=false;
    if(socket){socket.onopen=null;socket.onmessage=null;socket.onerror=null;socket.onclose=null;try{socket.close(code);}catch{}}
    this.#emit();
  }
  #retry(failure:ControlFailure){this.#failure=failure;this.#lost=true;this.#disconnect(failure==="TIMEOUT"?4101:failure==="TRANSPORT"?4103:failure==="PROTOCOL"||failure==="UNSUPPORTED_VERSION"?4102:4104);if(this.#stateStream!==null)this.#arm(1000,()=>this.#connect());}
  #connect(){
    if(!this.#stateStream||this.#socket)return;
    try{
      const url=new URL(this.#options.origin);if(url.protocol!=="https:")throw Error("HTTPS required");
      const socket=(this.#options.createSocket??(u=>new WebSocket(u)))("wss://"+url.host+"/ws/v1/control");this.#socket=socket;
      socket.onerror=()=>{if(this.#socket===socket)this.#retry("TRANSPORT");};
      socket.onclose=e=>{if(this.#socket===socket)this.#retry(e?.code===4002?"AUTHORITY_UNAVAILABLE":e?.code===4001?"TIMEOUT":
        e?.code===1008?"SESSION_OR_STREAM_FENCE":e?.code===1002?"PROTOCOL":"TRANSPORT");};
      socket.onmessage=e=>{
        if(this.#socket!==socket)return;
        try{
          const m=decodeControlMessage(e.data);
          if(this.#stream===null){
            if(m.type!=="control.hello"||m.seq!==1||m.payload.hardware_dispatch!==false)throw Error("Invalid Control hello");
            this.#presets=parsePresets(m.payload.capture_presets);this.#motionTest=m.payload.motion_test===true;this.#stream=m.stream_id;this.#seq=1;this.#send("control.bind",{state_stream:this.#stateStream});return;
          }
          if(m.stream_id!==this.#stream||m.seq!==this.#seq+1)throw Error("Invalid Control stream");
          if((this.#view&&this.#now()>=this.#livenessDeadline)||
            (this.#busy&&this.#now()>=this.#requestDeadline)){this.#retry("TIMEOUT");return;}
          if(m.type==="control.motion.clock"||m.type==="control.motion.receipt"){
            if(!this.#motionTest&&!this.#clock)throw Error("Unexpected Motion receipt");
            this.#seq=m.seq;this.#motion.receive(m.type,m.payload);return;
          }
          if(m.type==="control.motion.fault.receipt"){
            const r=this.#reset,p=m.payload;
            if(typeof p.request_id!=="string"||typeof p.code!=="string"||Object.keys(p).length!==2||
                !["ADMITTED","MOTION_CONTEXT_FENCE","MOTION_RESET_NOT_READY","MOTION_NOT_CONFIGURED",
                  "MOTION_TIME_FENCE","MOTION_UNAVAILABLE","MOTION_BUSY","GENERATION_CHANGED","MOTION_UNCONFIRMED"].includes(p.code))
              throw Error("Invalid Motion fault reset receipt");
            this.#seq=m.seq;
            if(!r||p.request_id!==r.request_id||r.phase!=="SENDING")return;
            // "ADMITTED" is never a successful reset readback. The Motion
            // status shown in the existing State stream remains authoritative.
            this.#finishReset(p.code==="ADMITTED"?"ADMITTED":
              p.code==="MOTION_UNCONFIRMED"||p.code==="GENERATION_CHANGED"?"UNCONFIRMED":"REJECTED",p.code);
            this.#emit();return;
          }
          if(m.type==="control.motion.speed.receipt"){
            const r=this.#speed,p=m.payload;
            if(typeof p.request_id!=="string"||typeof p.code!=="string"||Object.keys(p).length!==2||
                !["OK","MOTION_CONTEXT_FENCE","MOTION_SPEED_NOT_READY","MOTION_SPEED_REVISION_CHANGED",
                  "INVALID_MOTION_SPEED","MOTION_SPEED_REVISION_EXHAUSTED","MOTION_NOT_CONFIGURED",
                  "MOTION_TIME_FENCE","MOTION_UNAVAILABLE","MOTION_BUSY","GENERATION_CHANGED","MOTION_UNCONFIRMED"].includes(p.code))
              throw Error("Invalid Motion speed receipt");
            this.#seq=m.seq;
            // A late response can never mutate the projection or confirm a
            // different request. Reconnect also never reissues the old choice.
            if(!r||p.request_id!==r.request_id||r.phase!=="SENDING")return;
            if(p.code==="OK"){
              this.#speed={...r,phase:"AWAITING_READBACK",code:"AWAITING_READBACK"};
              if(this.#view)this.#reconcileSpeed(this.#view);
            }else this.#finishSpeed(p.code==="MOTION_UNCONFIRMED"||p.code==="GENERATION_CHANGED"?"UNCONFIRMED":"REJECTED",p.code);
            this.#emit();return;
          }
          if(m.type==="control.liveness"){
            if(!this.#view||Object.keys(m.payload).length!==0)throw Error("Invalid Control liveness");
            this.#seq=m.seq;this.#fresh();return;
          }
          if(m.type==="control.configuration.receipt"){
            if(!this.#configuration)throw Error("Unexpected configuration receipt");
            this.#configuration=parseConfiguration(m.payload,this.#configuration.request_id);
            this.#seq=m.seq;this.#fresh();this.#emit();return;
          }
          if(m.type==="control.power.receipt"){
            const p=parsePower(m.payload);
            if(!this.#power||this.#power.request_id!==p.request_id)throw Error("Unexpected power receipt");
            this.#applyPower(p);this.#seq=m.seq;this.#fresh();this.#emit();return;
          }
          if(m.type==="control.receipt"){
            const previous=this.#group?.results.find(r=>r.request_id===m.payload.request_id)??(this.#capture?.request_id===m.payload.request_id?this.#capture:null);
            if(!previous)throw Error("Unexpected capture receipt");
            const parsed=parseCapture(m.payload,previous.request_id);
            const confirmation=previous.confirmation_ms??(parsed.state==="COMPLETED"&&this.#captureStarted!==null?this.#now()-this.#captureStarted:undefined);
            const next={...parsed,camera_id:previous.camera_id,...(this.#captureStarted!==null?{started_at_ms:this.#captureStarted}:{}),...(confirmation!==undefined?{confirmation_ms:confirmation}:{})};
            if(this.#group){
              const results=this.#group.results.map(r=>r.request_id===next.request_id?next:r);
              this.#group={...this.#group,results,...(results.every(captureSettled)?{settled_ms:this.#group.settled_ms??this.#now()-this.#group.started_at_ms}:{})};
            }else this.#capture=next;
            this.#seq=m.seq;this.#fresh();this.#emit();return;
          }
          if(m.type==="control.update"){
            if(!this.#view)throw Error("Update before initial snapshot");
            this.#captureClock(m.payload);const v=parseView(m.payload), wasOwned=this.#view.owned, wasGeneration=this.#view.generation;
            this.#seq=m.seq;this.#apply(v);this.#fresh();this.#emit();
            // Updates never acknowledge a pending request, reset its timeout,
            // or move a running owner heartbeat deadline.
            if(!this.#busy&&(wasOwned!==v.owned||wasGeneration!==v.generation))this.#scheduleOwner();
            return;
          }
          if(m.type!=="control.snapshot"||!this.#busy)throw Error("Invalid Control response");
          this.#captureClock(m.payload);const v=parseView(m.payload);
          if(this.#actionPending&&this.#result){
            const confirmed=v.accepted&&(this.#result.kind==="take"?v.owned:!v.owned);
            this.#result={...this.#result,phase:confirmed?"confirmed":"denied"};
          }
          this.#seq=m.seq;this.#apply(v);this.#fresh();this.#busy=false;this.#requestDeadline=0;this.#actionPending=false;this.#lost=false;this.#failure=null;
          const queued=this.#queued;this.#queued=null;
          if(queued&&queued.generation===v.generation&&this.#send(queued.type,queued.payload))return;
          if(queued&&this.#result?.phase==="pending")this.#result={...this.#result,phase:"denied"};
          if(this.#configurationSync&&this.#configuration){
            this.#configurationSync=!this.#captureSend("control.configuration.status",{request_id:this.#configuration.request_id});
          }
          if(this.#captureSync){
            this.#captureSync=false;
            const unresolved=(this.#group?.results??(this.#capture?[this.#capture]:[])).filter(r=>!captureSettled(r));
            for(const r of unresolved)if(!this.#captureSend("control.capture.status",{request_id:r.request_id})){this.#captureSync=true;break;}
          }
          this.#emit();
          this.#scheduleOwner();
        }catch(error){this.#retry(error instanceof ProtocolError&&error.code==="UNSUPPORTED_VERSION"?"UNSUPPORTED_VERSION":"PROTOCOL");}
      };
      this.#arm(1800,()=>this.#retry("TIMEOUT"));
    }catch{this.#retry("TRANSPORT");}
  }
  #send(type:string,payload:Record<string,unknown>):boolean{
    if(!this.#socket||this.#socket.readyState!==1||!this.#stream||this.#busy)return false;
    if(this.#view&&this.#now()>=this.#livenessDeadline){this.#retry("TIMEOUT");return false;}
    this.#busy=true;this.#requestDeadline=this.#now()+1500;this.#actionPending=type==="control.take"||type==="control.release";this.#emit();
    try{this.#socket.send(JSON.stringify({version:PROTOCOL_VERSION,type,stream_id:this.#stream,payload}));}
    catch{this.#retry("TRANSPORT");return false;}
    this.#arm(1500,()=>this.#retry("TIMEOUT"));return true;
  }
  #tick(){const v=this.#view;if(!v)return;
    if(v.owned&&v.lease_id)this.#send("control.heartbeat",{generation:v.generation,lease_id:v.lease_id,sequence:++this.#heartbeat});
  }
  #action(type:"control.take"|"control.release",payload:Record<string,unknown>,generation:string):boolean{
    if(this.#view&&this.#now()>=this.#livenessDeadline){this.#retry("TIMEOUT");return false;}
    if(this.#queued||this.#actionPending)return false;
    this.#motion.invalidate();
    this.#result={kind:type==="control.take"?"take":"release",phase:"pending"};
    if(this.#busy){this.#queued={type,payload,generation};this.#emit();return true;}
    if(this.#send(type,payload))return true;
    if(this.#result.phase==="pending")this.#result={...this.#result,phase:"unconfirmed"};
    this.#emit();return false;
  }
  take():boolean{const v=this.#view;return !!v&&!v.owned&&!v.protection_active&&v.state!=="RESERVED"&&v.state!=="TRANSFER_PENDING"&&this.#action("control.take",{generation:v.generation},v.generation);}
  release():boolean{const v=this.#view;return !!v&&v.owned&&!!v.lease_id&&this.#action("control.release",{generation:v.generation,lease_id:v.lease_id},v.generation);}
}
