// Isolated continuous input producer, not an authority or motion estimator.
// The server anchor is a one-shot lower bound; a held vector is sampled only
// after receipt. No samples are queued, no lost receipt is retried.
export type MotionPad = "motion" | "slide";
export type MotionPhase = "down" | "move" | "up" | "cancel";
type Context = {generation:string;lease_id:string};
type Pending = {type:"clock"|"input";id:string;sent:number;begin?:boolean;zero?:boolean};
type Options = {
  context:()=>Context|null;
  send:(type:string,payload:Record<string,unknown>)=>boolean;
  now:()=>number;
  schedule:(cb:()=>void,ms:number)=>ReturnType<typeof setTimeout>;
  cancel:(id:ReturnType<typeof setTimeout>)=>void;
  nonce:()=>string;
};
const TTL=100, PERIOD=40;
const anchorId=(v:unknown):v is string=>typeof v==="string"&&/^[0-9a-f]{32}$/.test(v);
const same=(a:Context|null,b:Context|null)=>!!a&&!!b&&a.generation===b.generation&&a.lease_id===b.lease_id;

export class ManualMotion {
  #pad={motion:false,slide:false};
  #axes={drive:0,slide:0,turn:0};
  #context:Context|null=null;
  #pending:Pending|null=null;
  #anchor:string|null=null;
  #anchoredAt=0;
  #armed=false; // admission only, not hardware state
  #ending=false;
  #blocked=false;
  #sequence=0;
  #timer:ReturnType<typeof setTimeout>|null=null;
  #tag:object|null=null;
  private options:Options;
  constructor(options:Options){this.options=options;}
  #held(){return this.#pad.motion||this.#pad.slide;}
  #zero(){return this.#axes.drive===0&&this.#axes.slide===0&&this.#axes.turn===0;}
  #clearTimer(){
    this.#tag=null;
    if(this.#timer!==null){this.options.cancel(this.#timer);this.#timer=null;}
  }
  #schedule(ms:number,cb:()=>void){
    this.#clearTimer();
    const tag={};this.#tag=tag;
    this.#timer=this.options.schedule(()=>{
      if(this.#tag!==tag)return;
      this.#tag=null;this.#timer=null;cb();
    },ms);
  }
  invalidate(){
    // Old pointer movement after context loss cannot start a new gesture.
    this.#clearTimer();this.#context=null;this.#pending=null;this.#anchor=null;
    this.#armed=false;this.#ending=false;this.#sequence=0;this.#blocked=this.#held();
    this.#axes={drive:0,slide:0,turn:0};
  }
  reconcile(){if(this.#context&&!same(this.#context,this.options.context()))this.invalidate();}
  #send(type:string,payload:Record<string,unknown>,pending:Pending){
    if(this.#pending||!same(this.#context,this.options.context())){this.invalidate();return;}
    this.#pending=pending;
    if(!this.options.send(type,payload)){this.invalidate();return;}
    if(this.#pending===pending)this.#schedule(TTL,()=>this.invalidate());
  }
  #open(){
    const c=this.options.context();
    if(!c){this.#blocked=true;return;}
    let id:string;try{id=this.options.nonce();}catch{this.#blocked=true;return;}
    this.#context={...c};this.#ending=false;
    this.#send("control.motion.clock.request",{...c,request_id:id},
      {type:"clock",id,sent:this.options.now()});
  }
  #dispatch(begin=false){
    if(!this.#context||this.#pending||!this.#anchor)return;
    const now=this.options.now();
    if(!same(this.#context,this.options.context())||now-this.#anchoredAt>=TTL){this.invalidate();return;}
    if(begin&&this.#ending){this.invalidate();return;}
    const anchor=this.#anchor;this.#anchor=null;
    const zero=this.#ending||this.#zero();
    const vector=zero?{drive:0,slide:0,turn:0}:{...this.#axes};
    const payload={...this.#context,anchor,kind:begin?"BEGIN":"AXES",
      ...(begin?{}:{sequence:++this.#sequence,...vector})};
    this.#send("control.motion.input",payload,{type:"input",id:anchor,sent:now,begin,zero:!begin&&zero});
  }
  #finish(){
    if(!this.#context)return;
    this.#ending=true;
    // If BEGIN is in flight, its receipt may supply an anchor for zero.
    // If not yet admitted, no new BEGIN is emitted.
    if(this.#armed)this.#dispatch();
  }
  input(pad:MotionPad,phase:MotionPhase,x=0,y=0){
    this.reconcile();
    if(phase==="cancel"){
      this.#pad={motion:false,slide:false};this.#axes={drive:0,slide:0,turn:0};
      this.#blocked=false;this.#finish();return;
    }
    if(phase==="down"){
      if(this.#pad[pad])return;
      this.#pad[pad]=true;return; // neutral on touch
    }
    if(!this.#pad[pad])return;
    if(phase==="up"){
      this.#pad[pad]=false;
      if(pad==="motion"){this.#axes.drive=0;this.#axes.turn=0;}
      else this.#axes.slide=0;
      if(!this.#held())this.#blocked=false;
      if(this.#zero())this.#finish();
      else if(this.#armed&&!this.#ending)this.#dispatch(); // latest remaining axis
      return;
    }
    if(!Number.isFinite(x)||!Number.isFinite(y)||Math.abs(x)>1||Math.abs(y)>1){
      this.input(pad,"cancel");return;
    }
    if(this.#blocked||this.#ending)return;
    // Body +X forward, +Y left, +yaw counterclockwise.
    if(pad==="motion"){this.#axes.drive=-y;this.#axes.turn=-x;}
    else this.#axes.slide=-x;
    if(this.#zero()){this.#finish();return;}
    if(!this.#context)this.#open();
  }
  receive(kind:string,p:Record<string,unknown>){
    const pending=this.#pending;
    if(!pending)return; // late receipt after cancel/fence
    const clock=kind==="control.motion.clock";
    if((clock?"clock":"input")!==pending.type)return;
    if((clock?p.request_id:p.anchor)!==pending.id)return; // retired correlation
    const now=this.options.now();
    if(now-pending.sent>=TTL||!same(this.#context,this.options.context())){this.invalidate();return;}
    this.#pending=null;this.#clearTimer();
    if(clock){
      if(p.code!=="CLOCK"||!anchorId(p.anchor)||this.#ending||this.#zero()){
        this.invalidate();return;
      }
      this.#anchor=p.anchor;this.#anchoredAt=now;this.#dispatch(true);return;
    }
    if(p.code!=="ADMITTED"){this.invalidate();return;}
    if(pending.zero){
      this.invalidate();
      // An acknowledged intentional neutral is not a link failure. Discard
      // any displacement buffered while stopping; ONLY a later fresh move
      // may request a new gesture. SCH still requires measured standstill.
      if(p.next_anchor===null)this.#blocked=false;
      return;
    }
    if(!anchorId(p.next_anchor)){this.invalidate();return;}
    this.#anchor=p.next_anchor;this.#anchoredAt=now;
    if(pending.begin)this.#armed=true;
    if(this.#ending||pending.begin){this.#dispatch();return;}
    // Pace from transmission, not receipt; RTT consumes the existing TTL.
    this.#schedule(Math.max(0,PERIOD-(now-pending.sent)),()=>this.#dispatch());
  }
}
