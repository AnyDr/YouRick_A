// Independent Preview lease transport. No robot commands or State subscriptions.
import {decodeControlMessage,PROTOCOL_VERSION,ProtocolError} from "./stateProtocol";
type Socket=Pick<WebSocket,"readyState"|"onopen"|"onmessage"|"onerror"|"onclose"|"send"|"close">;
export type ControlView=Readonly<{state:"FREE"|"HELD"|"INHIBITED"|"TRANSFER_PENDING"|"RESERVED";generation:string;
  lease_id:string|null;owner_role:"INSPECTOR"|"DEVELOPER"|null;owned:boolean;link_warning:boolean;
  reason:string;protection_active:boolean;accepted:boolean;hardware_dispatch:false;
  reserved_role:"INSPECTOR"|"DEVELOPER"|null;reservation_seconds:number|null}>;
export type ControlAction=Readonly<{kind:"take"|"release";phase:"pending"|"confirmed"|"denied"|"unconfirmed"}>;
export type ControlFailure="TRANSPORT"|"TIMEOUT"|"PROTOCOL"|"UNSUPPORTED_VERSION"|"SESSION_OR_STREAM_FENCE"|"AUTHORITY_UNAVAILABLE";
export type ControlSnapshot=Readonly<{view:ControlView|null;busy:boolean;connected:boolean;stream:string|null;action:ControlAction|null;lost:boolean;failure:ControlFailure|null}>;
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
  return Object.freeze({...p}) as ControlView;
}
type Options={origin:string;onChange:()=>void;createSocket?:(url:string)=>Socket;
  schedule?:(cb:()=>void,ms:number)=>ReturnType<typeof setTimeout>;cancel?:(id:ReturnType<typeof setTimeout>)=>void;now?:()=>number};
export class ControlChannel{
  #options:Options;#stateStream:string|null=null;#socket:Socket|null=null;#stream:string|null=null;#seq=0;#heartbeat=0;
  #queued:{type:"control.take"|"control.release";payload:Record<string,unknown>;generation:string}|null=null;#actionPending=false;#result:ControlAction|null=null;#lost=false;#failure:ControlFailure|null=null;
  #timer:ReturnType<typeof setTimeout>|null=null;#timerTag:object|null=null;#view:ControlView|null=null;#busy=false;
  #liveness:ReturnType<typeof setTimeout>|null=null;#livenessTag:object|null=null;#livenessDeadline=0;#requestDeadline=0;
  #countdown:ReturnType<typeof setTimeout>|null=null;#reservationDeadline:number|null=null;
  constructor(options:Options){this.#options=options;}
  #now(){return (this.#options.now??(()=>performance.now()))();}
  get snapshot():ControlSnapshot{
    if(this.#view&&this.#now()>=this.#livenessDeadline)
      return {view:null,busy:this.#busy,connected:false,stream:this.#stateStream,action:this.#result,lost:true,failure:"TIMEOUT"};
    const view=this.#view&&this.#reservationDeadline!==null?
    {...this.#view,reservation_seconds:Math.max(0,Math.ceil((this.#reservationDeadline-this.#now())/1000))}:this.#view;
    return {view,busy:this.#busy,connected:this.#view!==null,stream:this.#stateStream,action:this.#result,lost:this.#lost,failure:this.#failure};}
  #emit(){this.#options.onChange();}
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
    this.#view=v;
  }
  #scheduleOwner(){this.#cancel();if(this.#view?.owned&&this.#view.lease_id)this.#arm(500,()=>this.#tick());}
  start(stateStream:string){if(this.#stateStream===stateStream)return;this.stop();this.#stateStream=stateStream;this.#connect();}
  stop(){this.#stateStream=null;this.#result=null;this.#lost=false;this.#failure=null;this.#disconnect();}
  #disconnect(){
    if(this.#result?.phase==="pending")this.#result={...this.#result,phase:"unconfirmed"};
    this.#cancel();this.#clearLiveness();this.#clearCountdown();const socket=this.#socket;this.#socket=null;this.#stream=null;this.#seq=0;this.#heartbeat=0;this.#view=null;this.#busy=false;this.#requestDeadline=0;this.#queued=null;this.#actionPending=false;
    if(socket){socket.onopen=null;socket.onmessage=null;socket.onerror=null;socket.onclose=null;try{socket.close();}catch{}}
    this.#emit();
  }
  #retry(failure:ControlFailure){this.#failure=failure;this.#lost=true;this.#disconnect();if(this.#stateStream!==null)this.#arm(1000,()=>this.#connect());}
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
            this.#stream=m.stream_id;this.#seq=1;this.#send("control.bind",{state_stream:this.#stateStream});return;
          }
          if(m.stream_id!==this.#stream||m.seq!==this.#seq+1)throw Error("Invalid Control stream");
          if((this.#view&&this.#now()>=this.#livenessDeadline)||
            (this.#busy&&this.#now()>=this.#requestDeadline)){this.#retry("TIMEOUT");return;}
          if(m.type==="control.liveness"){
            if(!this.#view||Object.keys(m.payload).length!==0)throw Error("Invalid Control liveness");
            this.#seq=m.seq;this.#fresh();return;
          }
          if(m.type==="control.update"){
            if(!this.#view)throw Error("Update before initial snapshot");
            const v=parseView(m.payload), wasOwned=this.#view.owned, wasGeneration=this.#view.generation;
            this.#seq=m.seq;this.#apply(v);this.#fresh();this.#emit();
            // Updates never acknowledge a pending request, reset its timeout,
            // or move a running owner heartbeat deadline.
            if(!this.#busy&&(wasOwned!==v.owned||wasGeneration!==v.generation))this.#scheduleOwner();
            return;
          }
          if(m.type!=="control.snapshot"||!this.#busy)throw Error("Invalid Control response");
          const v=parseView(m.payload);
          if(this.#actionPending&&this.#result){
            const confirmed=v.accepted&&(this.#result.kind==="take"?v.owned:!v.owned);
            this.#result={...this.#result,phase:confirmed?"confirmed":"denied"};
          }
          this.#seq=m.seq;this.#apply(v);this.#fresh();this.#busy=false;this.#requestDeadline=0;this.#actionPending=false;this.#lost=false;this.#failure=null;
          const queued=this.#queued;this.#queued=null;
          if(queued&&queued.generation===v.generation&&this.#send(queued.type,queued.payload))return;
          if(queued&&this.#result?.phase==="pending")this.#result={...this.#result,phase:"denied"};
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
    this.#result={kind:type==="control.take"?"take":"release",phase:"pending"};
    if(this.#busy){this.#queued={type,payload,generation};this.#emit();return true;}
    if(this.#send(type,payload))return true;
    if(this.#result.phase==="pending")this.#result={...this.#result,phase:"unconfirmed"};
    this.#emit();return false;
  }
  take():boolean{const v=this.#view;return !!v&&!v.owned&&!v.protection_active&&v.state!=="RESERVED"&&v.state!=="TRANSFER_PENDING"&&this.#action("control.take",{generation:v.generation},v.generation);}
  release():boolean{const v=this.#view;return !!v&&v.owned&&!!v.lease_id&&this.#action("control.release",{generation:v.generation,lease_id:v.lease_id},v.generation);}
}
