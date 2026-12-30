// Current held vector sampled on independent server credits. Admission
// receipts never pace the stream; ordinary neutral retires immediately.
export type MotionPad = "motion" | "slide";
export type MotionPhase = "down" | "move" | "up" | "cancel";
type Context = {generation:string;lease_id:string};
type Options = {
  context:()=>Context|null;
  send:(type:string,payload:Record<string,unknown>)=>boolean;
  canSample:()=>boolean;
  now:()=>number;
  schedule:(cb:()=>void,ms:number)=>ReturnType<typeof setTimeout>;
  cancel:(id:ReturnType<typeof setTimeout>)=>void;
  nonce:()=>string;
};
const TTL=100;
const anchorId=(v:unknown):v is string=>typeof v==="string"&&/^[0-9a-f]{32}$/.test(v);
const same=(a:Context|null,b:Context|null)=>!!a&&!!b&&a.generation===b.generation&&a.lease_id===b.lease_id;

export class ManualMotion {
  #pad={motion:false,slide:false};
  #axes={drive:0,slide:0,turn:0};
  #gesture:{context:Context;id:string;sequence:number;credits:string[];expires:number}|null=null;
  #blocked=false;
  #timer:ReturnType<typeof setTimeout>|null=null;
  private options:Options;
  constructor(options:Options){this.options=options;}
  #held(){return this.#pad.motion||this.#pad.slide;}
  #zero(){return this.#axes.drive===0&&this.#axes.slide===0&&this.#axes.turn===0;}
  #clearTimer(){
    if(this.#timer!==null){this.options.cancel(this.#timer);this.#timer=null;}
  }
  #watch(){
    const g=this.#gesture;if(!g)return;
    this.#clearTimer();
    g.expires=this.options.now()+TTL;
    this.#timer=this.options.schedule(()=>{
      if(this.#gesture===g&&this.options.now()>=g.expires)this.#finish(true);
    },TTL);
  }
  #finish(block:boolean){
    const g=this.#gesture;
    // Retire before sending; late receipts and synchronous transport failures
    // cannot resurrect this gesture or reenter the release path.
    this.#gesture=null;this.#clearTimer();
    this.#blocked=block&&this.#held();
    this.#axes={drive:0,slide:0,turn:0};
    if(g&&same(g.context,this.options.context()))
      this.options.send("control.motion.input",{...g.context,request_id:g.id,
        kind:"RELEASE",sequence:g.sequence+1});
  }
  invalidate(){this.#finish(true);}
  reconcile(){
    if(this.#gesture&&!same(this.#gesture.context,this.options.context()))this.invalidate();
  }
  #open(){
    const c=this.options.context();
    if(!c){this.#blocked=true;return;}
    let id:string;try{id=this.options.nonce();}catch{this.#blocked=true;return;}
    this.#gesture={context:{...c},id,sequence:0,credits:[],expires:this.options.now()+TTL};
    if(!this.options.send("control.motion.clock.request",{...c,request_id:id})){
      this.invalidate();return;
    }
    this.#watch();
  }
  input(pad:MotionPad,phase:MotionPhase,x=0,y=0){
    this.reconcile();
    if(phase==="cancel"){
      this.#pad={motion:false,slide:false};this.#finish(false);return;
    }
    if(phase==="down"){
      if(!this.#pad[pad])this.#pad[pad]=true;
      return; // neutral on touch
    }
    if(!this.#pad[pad])return;
    if(phase==="up"){
      this.#pad[pad]=false;
      if(pad==="motion"){this.#axes.drive=0;this.#axes.turn=0;}
      else this.#axes.slide=0;
      if(!this.#held())this.#blocked=false;
      if(this.#zero()&&this.#gesture)this.#finish(false);
      return;
    }
    if(!Number.isFinite(x)||!Number.isFinite(y)||Math.abs(x)>1||Math.abs(y)>1){
      this.input(pad,"cancel");return;
    }
    if(this.#blocked)return;
    // Body +X forward, +Y left, +yaw counterclockwise.
    if(pad==="motion"){this.#axes.drive=-y;this.#axes.turn=-x;}
    else this.#axes.slide=-x;
    if(this.#zero()){this.#finish(false);return;}
    if(!this.#gesture)this.#open();
  }
  receive(kind:string,p:Record<string,unknown>){
    const g=this.#gesture;
    if(!g||p.request_id!==g.id)return; // old request never affects new gesture
    if(!same(g.context,this.options.context())||this.options.now()>=g.expires){
      this.invalidate();return;
    }
    if(kind==="control.motion.receipt"){
      if(typeof p.sequence!=="number"||!Number.isSafeInteger(p.sequence)||
         p.sequence<0||p.sequence>g.sequence||typeof p.code!=="string"){
        this.invalidate();return;
      }
      if(p.code!=="ADMITTED")this.invalidate();
      return;
    }
    if(p.code!=="CLOCK"||!anchorId(p.anchor)){this.invalidate();return;}
    if(g.credits.includes(p.anchor))return;
    g.credits.push(p.anchor);if(g.credits.length>3)g.credits.shift();
    this.#watch();
    // Never queue a vector in the browser's WebSocket buffer. A later credit
    // samples the current input instead; the server's original TTL is decisive.
    if(!this.options.canSample())return;
    if(this.#zero()||g.sequence>=Number.MAX_SAFE_INTEGER-1){this.#finish(false);return;}
    if(!this.options.send("control.motion.input",{...g.context,request_id:g.id,
      anchor:p.anchor,kind:"AXES",sequence:++g.sequence,...this.#axes}))this.invalidate();
  }
}
