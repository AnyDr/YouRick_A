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
  schedule?:(cb:()=>void,ms:number)=>ReturnType<typeof setTimeout>;cancel?:(id:ReturnType<typeof setTimeout>)=>void};
export class ControlChannel{
  #options:Options;#stateStream:string|null=null;#socket:Socket|null=null;#stream:string|null=null;#seq=0;#heartbeat=0;
  #queued:{type:"control.take"|"control.release";payload:Record<string,unknown>;generation:string}|null=null;#actionPending=false;#result:ControlAction|null=null;#lost=false;#failure:ControlFailure|null=null;
  #timer:ReturnType<typeof setTimeout>|null=null;#timerTag:object|null=null;#view:ControlView|null=null;#busy=false;
  constructor(options:Options){this.#options=options;}
  get snapshot():ControlSnapshot{return {view:this.#view,busy:this.#busy,connected:this.#view!==null,stream:this.#stateStream,action:this.#result,lost:this.#lost,failure:this.#failure};}
  #emit(){this.#options.onChange();}
  #cancel(){this.#timerTag=null;if(this.#timer!==null){(this.#options.cancel??clearTimeout)(this.#timer);this.#timer=null;}}
  #arm(ms:number,cb:()=>void){this.#cancel();const tag={};this.#timerTag=tag;
    this.#timer=(this.#options.schedule??setTimeout)(()=>{if(this.#timerTag!==tag)return;this.#timer=null;this.#timerTag=null;cb();},ms);}
  start(stateStream:string){if(this.#stateStream===stateStream)return;this.stop();this.#stateStream=stateStream;this.#connect();}
  stop(){this.#stateStream=null;this.#result=null;this.#lost=false;this.#failure=null;this.#disconnect();}
  #disconnect(){
    if(this.#result?.phase==="pending")this.#result={...this.#result,phase:"unconfirmed"};
    this.#cancel();const socket=this.#socket;this.#socket=null;this.#stream=null;this.#seq=0;this.#heartbeat=0;this.#view=null;this.#busy=false;this.#queued=null;this.#actionPending=false;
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
          if(m.type!=="control.snapshot"||m.stream_id!==this.#stream||m.seq!==this.#seq+1||!this.#busy)throw Error("Invalid Control stream");
          const v=parseView(m.payload);if(v.generation!==this.#view?.generation)this.#heartbeat=0;
          if(this.#actionPending&&this.#result){
            const confirmed=v.accepted&&(this.#result.kind==="take"?v.owned:!v.owned);
            this.#result={...this.#result,phase:confirmed?"confirmed":"denied"};
          }
          this.#seq=m.seq;this.#view=v;this.#busy=false;this.#actionPending=false;this.#lost=false;this.#failure=null;
          const queued=this.#queued;this.#queued=null;
          if(queued&&queued.generation===v.generation&&this.#send(queued.type,queued.payload))return;
          if(queued&&this.#result?.phase==="pending")this.#result={...this.#result,phase:"denied"};
          this.#emit();
          this.#arm(500,()=>this.#tick());
        }catch(error){this.#retry(error instanceof ProtocolError&&error.code==="UNSUPPORTED_VERSION"?"UNSUPPORTED_VERSION":"PROTOCOL");}
      };
      this.#arm(1800,()=>this.#retry("TIMEOUT"));
    }catch{this.#retry("TRANSPORT");}
  }
  #send(type:string,payload:Record<string,unknown>):boolean{
    if(!this.#socket||this.#socket.readyState!==1||!this.#stream||this.#busy)return false;
    this.#busy=true;this.#actionPending=type==="control.take"||type==="control.release";this.#emit();
    try{this.#socket.send(JSON.stringify({version:PROTOCOL_VERSION,type,stream_id:this.#stream,payload}));}
    catch{this.#retry("TRANSPORT");return false;}
    this.#arm(1500,()=>this.#retry("TIMEOUT"));return true;
  }
  #tick(){const v=this.#view;if(!v)return;
    if(v.owned&&v.lease_id)this.#send("control.heartbeat",{generation:v.generation,lease_id:v.lease_id,sequence:++this.#heartbeat});
    else this.#send("control.status",{});
  }
  #action(type:"control.take"|"control.release",payload:Record<string,unknown>,generation:string):boolean{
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
