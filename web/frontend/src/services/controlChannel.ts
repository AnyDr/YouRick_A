// Independent Preview lease transport. No robot commands or State subscriptions.
import {decodeControlMessage,PROTOCOL_VERSION} from "./stateProtocol";
type Socket=Pick<WebSocket,"readyState"|"onopen"|"onmessage"|"onerror"|"onclose"|"send"|"close">;
export type ControlView=Readonly<{state:"FREE"|"HELD"|"INHIBITED"|"TRANSFER_PENDING";generation:string;
  lease_id:string|null;owner_role:"INSPECTOR"|"DEVELOPER"|null;owned:boolean;link_warning:boolean;
  reason:string;protection_active:boolean;accepted:boolean;hardware_dispatch:false}>;
export type ControlSnapshot=Readonly<{view:ControlView|null;busy:boolean;connected:boolean;stream:string|null}>;
const validId=(x:unknown):x is string=>typeof x==="string"&&/^[0-9a-f]{32}$/.test(x);
function parseView(p:Record<string,unknown>):ControlView {
  if(!["FREE","HELD","INHIBITED","TRANSFER_PENDING"].includes(String(p.state))||!validId(p.generation)||
    !(p.lease_id===null||validId(p.lease_id))||!(p.owner_role===null||p.owner_role==="INSPECTOR"||p.owner_role==="DEVELOPER")||
    typeof p.owned!=="boolean"||p.owned!==(p.lease_id!==null)||typeof p.link_warning!=="boolean"||
    typeof p.protection_active!=="boolean"||typeof p.accepted!=="boolean"||typeof p.reason!=="string"||
    p.hardware_dispatch!==false||(p.state==="HELD")!==(p.owner_role!==null)||(p.owned&&p.state!=="HELD"))
    throw Error("Invalid Control projection");
  return Object.freeze({...p}) as ControlView;
}
type Options={origin:string;onChange:()=>void;createSocket?:(url:string)=>Socket;
  schedule?:(cb:()=>void,ms:number)=>ReturnType<typeof setTimeout>;cancel?:(id:ReturnType<typeof setTimeout>)=>void};
export class ControlChannel{
  #options:Options;#stateStream:string|null=null;#socket:Socket|null=null;#stream:string|null=null;#seq=0;#heartbeat=0;
  #queued:{type:"control.take"|"control.release";payload:Record<string,unknown>;generation:string}|null=null;#actionPending=false;
  #timer:ReturnType<typeof setTimeout>|null=null;#timerTag:object|null=null;#view:ControlView|null=null;#busy=false;
  constructor(options:Options){this.#options=options;}
  get snapshot():ControlSnapshot{return {view:this.#view,busy:this.#busy,connected:this.#view!==null,stream:this.#stateStream};}
  #emit(){this.#options.onChange();}
  #cancel(){this.#timerTag=null;if(this.#timer!==null){(this.#options.cancel??clearTimeout)(this.#timer);this.#timer=null;}}
  #arm(ms:number,cb:()=>void){this.#cancel();const tag={};this.#timerTag=tag;
    this.#timer=(this.#options.schedule??setTimeout)(()=>{if(this.#timerTag!==tag)return;this.#timer=null;this.#timerTag=null;cb();},ms);}
  start(stateStream:string){if(this.#stateStream===stateStream)return;this.stop();this.#stateStream=stateStream;this.#connect();}
  stop(){this.#stateStream=null;this.#disconnect();}
  #disconnect(){
    this.#cancel();const socket=this.#socket;this.#socket=null;this.#stream=null;this.#seq=0;this.#heartbeat=0;this.#view=null;this.#busy=false;this.#queued=null;this.#actionPending=false;
    if(socket){socket.onopen=null;socket.onmessage=null;socket.onerror=null;socket.onclose=null;try{socket.close();}catch{}}
    this.#emit();
  }
  #retry(){this.#disconnect();if(this.#stateStream!==null)this.#arm(1000,()=>this.#connect());}
  #connect(){
    if(!this.#stateStream||this.#socket)return;
    try{
      const url=new URL(this.#options.origin);if(url.protocol!=="https:")throw Error("HTTPS required");
      const socket=(this.#options.createSocket??(u=>new WebSocket(u)))("wss://"+url.host+"/ws/v1/control");this.#socket=socket;
      socket.onerror=socket.onclose=()=>{if(this.#socket===socket)this.#retry();};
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
          this.#seq=m.seq;this.#view=v;this.#busy=false;this.#actionPending=false;this.#emit();
          const queued=this.#queued;this.#queued=null;
          if(queued&&queued.generation===v.generation&&this.#send(queued.type,queued.payload))return;
          this.#arm(500,()=>this.#tick());
        }catch{this.#retry();}
      };
      this.#arm(1800,()=>this.#retry());
    }catch{this.#retry();}
  }
  #send(type:string,payload:Record<string,unknown>):boolean{
    if(!this.#socket||this.#socket.readyState!==1||!this.#stream||this.#busy)return false;
    this.#busy=true;this.#actionPending=type==="control.take"||type==="control.release";this.#emit();
    try{this.#socket.send(JSON.stringify({version:PROTOCOL_VERSION,type,stream_id:this.#stream,payload}));}
    catch{this.#retry();return false;}
    this.#arm(1500,()=>this.#retry());return true;
  }
  #tick(){const v=this.#view;if(!v)return;
    if(v.owned&&v.lease_id)this.#send("control.heartbeat",{generation:v.generation,lease_id:v.lease_id,sequence:++this.#heartbeat});
    else this.#send("control.status",{});
  }
  #action(type:"control.take"|"control.release",payload:Record<string,unknown>,generation:string):boolean{
    if(this.#queued||this.#actionPending)return false;
    if(this.#busy){this.#queued={type,payload,generation};return true;}
    return this.#send(type,payload);
  }
  take():boolean{const v=this.#view;return !!v&&!v.owned&&!v.protection_active&&this.#action("control.take",{generation:v.generation},v.generation);}
  release():boolean{const v=this.#view;return !!v&&v.owned&&!!v.lease_id&&this.#action("control.release",{generation:v.generation,lease_id:v.lease_id},v.generation);}
}
