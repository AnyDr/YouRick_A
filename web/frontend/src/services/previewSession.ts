// Existing Preview session API, one check/action owner. No WSS authentication,
// lease, physical dispatch or screen ownership. The mounted WSS Runtime
// uses this single session owner.
import type { TimerDriver } from "./subscriptionManager";
import type { RuntimeStatus, WssStateRuntime } from "./wssStateRuntime";

const SESSION_PATH = "/api/v1/development/session";
const CHECK_TIMEOUT_MS = 2500, ACTION_TIMEOUT_MS = 5000, CHECK_INTERVAL_MS = 2000;
const INITIAL_WINDOW_MS = 60000;
type Timer = ReturnType<typeof setTimeout>;
const defaultTimers: TimerDriver = {schedule:(cb,ms)=>setTimeout(cb,ms),cancel:t=>clearTimeout(t)};
export type SessionState = "LOCAL_PREVIEW" | "AUTHENTICATED" | "AUTH_REQUIRED" | "CHECKING" | "UNAVAILABLE";
export type SessionRole = "INSPECTOR" | "OBSERVER" | "DEVELOPER";
const validRole=(role:unknown):role is SessionRole=>role==="INSPECTOR"||role==="OBSERVER"||role==="DEVELOPER";
type CameraAvailability = "UNKNOWN"|"PARTIAL"|"READY"|"UNAVAILABLE";
type PublicCameras = Readonly<{inspection:CameraAvailability;course:CameraAvailability;ready:number|null}>;
function publicCameras(raw:unknown):PublicCameras|null {
  if(!raw||typeof raw!=="object")return null;
  const v=raw as Record<string,unknown>,valid=["UNKNOWN","PARTIAL","READY","UNAVAILABLE"];
  return valid.includes(String(v.inspection))&&valid.includes(String(v.course))&&
    (v.ready===null||typeof v.ready==="number"&&Number.isInteger(v.ready)&&v.ready>=0&&v.ready<=5)?
    {inspection:v.inspection as CameraAvailability,course:v.course as CameraAvailability,ready:v.ready as number|null}:null;
}
type Result = {ok:boolean;state?:string;role?:unknown;retryAfter?:number;storageAvailable?:unknown;cameraAvailability?:unknown};
type Runtime = Pick<WssStateRuntime,"status"|"retryAvailable"|"start"|"stop"|"retry">;
type Operation = "check" | "/login" | "/observe" | "/developer" | "/logout";
export type SessionSnapshot = Readonly<{
  state:SessionState; role:SessionRole|null; roleSynchronizing:boolean; pending:boolean; logoutRequested:boolean; confirmedAccess:boolean; canLogout:boolean;
  workAllowed:boolean; retryAvailable:boolean; initialExhausted:boolean;
  outageMs:number; message:string; storageAvailable:boolean|null; cameraAvailability?:PublicCameras|null;
}>;
type Options = {fetch?:typeof fetch;now?:()=>number;timers?:TimerDriver;onState?:(state:SessionSnapshot)=>void};
const authorized = (state:unknown): state is "AUTHENTICATED"|"LOCAL_PREVIEW" =>
  state==="AUTHENTICATED"||state==="LOCAL_PREVIEW";

export class PreviewSession {
  readonly #runtime: Runtime;
  readonly #options: Options;
  readonly #fetch: typeof fetch;
  readonly #now: ()=>number;
  readonly #timers: TimerDriver;
  #state:SessionState="CHECKING";
  #role:SessionRole|null=null;
  #roleSynchronizing=false;
  #running=false;
  #confirmedAccess=false;
  #lastAuth:"AUTHENTICATED"|"LOCAL_PREVIEW"|null=null;
  #logoutRequested=false;
  #returnCheck=false;
  #reconfirmReady=false;
  #accessRejected=false;
  #allowReconfirm=false;
  #initialExhausted=false;
  #outageSince:number|null=null;
  #message="";
  #storageAvailable:boolean|null=null;
  #cameraAvailability:PublicCameras|null=null;
  #request:{token:symbol;controller:AbortController;operation:Operation;deadline:number;started:number}|null=null;
  #timer:Timer|null=null;
  #timerToken:symbol|null=null;

  constructor(runtime:Runtime,options:Options={}) {
    this.#runtime=runtime;this.#options=options;
    this.#fetch=options.fetch??((input,init)=>fetch(input,init));
    this.#now=options.now??(()=>performance.now());this.#timers=options.timers??defaultTimers;
  }
  get snapshot():SessionSnapshot {
    const pending=this.#returnCheck||(this.#request!==null&&this.#request.operation!=="check");
    const confirmedAccess=this.#confirmedAccess&&!this.#logoutRequested&&!this.#accessRejected;
    return Object.freeze({state:this.#state,role:this.#logoutRequested?null:this.#role,roleSynchronizing:this.#roleSynchronizing,pending,logoutRequested:this.#logoutRequested,confirmedAccess,
      canLogout:this.#running&&!pending&&(this.#logoutRequested||this.#lastAuth==="AUTHENTICATED"),
      workAllowed:confirmedAccess&&!this.#reconfirmReady&&authorized(this.#state)&&this.#runtime.status==="READY",
      retryAvailable:this.#running&&!pending&&!this.#logoutRequested&&
        (this.#initialExhausted||(confirmedAccess&&this.#runtime.retryAvailable)||
          (this.#accessRejected&&!this.#allowReconfirm&&authorized(this.#state))),
      initialExhausted:this.#initialExhausted,storageAvailable:this.#storageAvailable,cameraAvailability:this.#state==="AUTH_REQUIRED"?this.#cameraAvailability:null,
      outageMs:this.#outageSince===null?0:Math.max(0,this.#now()-this.#outageSince),message:this.#message});
  }
  #emit():void {
    try{this.#options.onState?.(this.snapshot);}catch{console.error("Preview session listener failed");}
  }
  #cancelTimer():void {
    this.#timerToken=null;if(this.#timer!==null)this.#timers.cancel(this.#timer);this.#timer=null;
  }
  #arm(delay:number,callback:()=>void):void {
    this.#cancelTimer();const token=Symbol();this.#timerToken=token;
    this.#timer=this.#timers.schedule(()=>{
      if(!this.#running||this.#timerToken!==token)return;
      this.#timer=null;this.#timerToken=null;callback();
    },Math.max(0,Math.ceil(delay)));
  }
  #cancelRequest():void {
    const request=this.#request;this.#request=null;request?.controller.abort();this.#cancelTimer();
  }
  start():void {
    if(this.#running)return;
    this.#running=true;this.#storageAvailable=null;this.#cameraAvailability=null;this.#state="CHECKING";this.#outageSince=this.#now();
    this.#initialExhausted=false;this.#message="";this.#emit();this.#check();
  }
  stop():void {
    this.#running=false;this.#role=null;this.#roleSynchronizing=false;this.#storageAvailable=null;this.#cameraAvailability=null;this.#cancelRequest();this.#confirmedAccess=false;this.#logoutRequested=false;
    this.#returnCheck=false;this.#reconfirmReady=false;this.#lastAuth=null;this.#accessRejected=false;this.#allowReconfirm=false;this.#initialExhausted=false;
    this.#outageSince=null;this.#message="";this.#state="CHECKING";this.#runtime.stop();this.#emit();
  }
  // Runtime may report a confirmed Registry 401/403 before the periodic
  // session check. Purge authorization projection, but do not infer logout from
  // socket errors. A positive GET alone cannot loop on repeatedly denied data.
  onRuntimeStatus(status:RuntimeStatus):void {
    if(!this.#running)return;
    if(status==="READY"||status==="AUTH_REQUIRED"||status==="RECOVERING"||status==="RETRY_REQUIRED")this.#roleSynchronizing=false;
    // A replacement State stream can use a rotated cookie (another tab).
    // Confirm the role once after recovery before re-enabling work; a check
    // issued before READY is not sufficient.
    if((status==="RECOVERING"||status==="RETRY_REQUIRED")&&this.#lastAuth==="AUTHENTICATED"&&!this.#logoutRequested)
      this.#reconfirmReady=true;
    if(status==="AUTH_REQUIRED"&&!this.#logoutRequested){
      this.#confirmedAccess=false;this.#accessRejected=true;this.#allowReconfirm=false;
      this.#message="Data access denied. Retry connection or logout.";
    }
    if(!this.#request&&(status==="READY"||this.#timer===null))
      this.#scheduleCheck(false);
    this.#emit();
  }
  retry():boolean {
    if(!this.snapshot.retryAvailable)return false;
    if(this.#initialExhausted){
      this.#initialExhausted=false;this.#outageSince=this.#now();this.#message="";
      this.#state="CHECKING";this.#emit();this.#check();return true;
    }
    if(this.#accessRejected){
      this.#allowReconfirm=true;this.#message="";this.#cancelRequest();this.#check();return true;
    }
    const accepted=this.#runtime.retry();this.#emit();return accepted;
  }
  login(pin:string):boolean {
    if(!this.#running||this.snapshot.pending||this.#logoutRequested||this.#state!=="AUTH_REQUIRED")return false;
    this.#cancelRequest();this.#storageAvailable=null;this.#cameraAvailability=null;this.#message="";this.#requestOperation("/login",pin);return true;
  }
  observe():boolean {
    if(!this.#running||this.snapshot.pending||this.#logoutRequested||this.#state!=="AUTH_REQUIRED")return false;
    this.#cancelRequest();this.#storageAvailable=null;this.#cameraAvailability=null;this.#message="";this.#requestOperation("/observe");return true;
  }
  elevateDeveloper(pin:string):boolean {
    if(!this.#running||this.snapshot.pending||!this.snapshot.workAllowed||this.#role===null||this.#role==="DEVELOPER")return false;
    this.#cancelRequest();this.#message="";this.#requestOperation("/developer",pin);return true;
  }
  logout():boolean {
    if(!this.#running||this.snapshot.pending||
        (!this.#logoutRequested&&this.#lastAuth!=="AUTHENTICATED"&&this.#state!=="AUTHENTICATED"))return false;
    this.#cancelRequest();this.#storageAvailable=null;this.#cameraAvailability=null;this.#logoutRequested=true;this.#confirmedAccess=false;this.#roleSynchronizing=false;
    this.#allowReconfirm=false;this.#reconfirmReady=false;this.#initialExhausted=false;this.#message="";
    this.#state="CHECKING";this.#runtime.stop();this.#requestOperation("/logout");return true;
  }
  /** Explicit Login/return navigation may request current session confirmation. */
  checkNow():boolean {
    if(!this.#running||this.snapshot.pending||!this.snapshot.workAllowed)return false;
    this.#cancelRequest();this.#returnCheck=true;this.#state="CHECKING";this.#message="";this.#check();return true;
  }
  clearMessage():void { if(this.#message){this.#message="";this.#emit();} }
  #finiteInitial():boolean { return !this.#confirmedAccess&&!this.#logoutRequested&&!this.#accessRejected; }
  #remaining():number {
    return this.#finiteInitial()&&this.#outageSince!==null
      ? INITIAL_WINDOW_MS-(this.#now()-this.#outageSince):Infinity;
  }
  #exhausted():void {
    this.#cancelTimer();this.#storageAvailable=null;this.#cameraAvailability=null;this.#initialExhausted=true;this.#state="UNAVAILABLE";
    this.#message="Check robot power and Wi-Fi";this.#emit();
  }
  #check():void {
    if(!this.#running||this.#request||this.#initialExhausted)return;
    if(this.#remaining()<=0){this.#exhausted();return;}
    if(this.#readyReconfirmation()){
      this.#reconfirmReady=false;this.#state="CHECKING";
    }
    this.#requestOperation("check");
  }
  #requestOperation(operation:Operation,pin?:string):void {
    if(!this.#running||this.#request)return;
    this.#cancelTimer();
    const started=this.#now(),controller=new AbortController(),token=Symbol();
    const timeout=operation==="check"?Math.min(CHECK_TIMEOUT_MS,this.#remaining()):ACTION_TIMEOUT_MS;
    this.#request={token,controller,operation,started,deadline:started+timeout};
    this.#arm(timeout,()=>this.#failed(token));
    this.#emit();
    if(this.#request?.token!==token)return;
    const init:RequestInit={signal:controller.signal,cache:"no-store",credentials:"same-origin",
      method:operation==="check"?"GET":"POST"};
    if(pin!==undefined){init.headers={"Content-Type":"application/json"};init.body=JSON.stringify({pin});}
    void (async()=>{
      try{
        const res=await this.#fetch(SESSION_PATH+(operation==="check"?"":operation),init);
        if(this.#request?.token!==token)return;
        const raw=await res.json() as {state?:string;role?:unknown;hardware_dispatch?:boolean;retry_after?:number;storage_available?:unknown;camera_availability?:unknown};
        if(this.#request?.token!==token)return;
        if(raw.hardware_dispatch!==false)throw Error("Unexpected preview response");
        this.#complete(token,{ok:res.ok,state:raw.state,role:raw.role,retryAfter:raw.retry_after,storageAvailable:raw.storage_available,cameraAvailability:raw.camera_availability});
      }catch{this.#failed(token);}
    })();
  }
  #take(token:symbol){
    const request=this.#request;
    if(!this.#running||request?.token!==token)return null;
    this.#request=null;this.#returnCheck=false;this.#cancelTimer();return request;
  }
  #complete(token:symbol,result:Result):void {
    if(this.#request?.token!==token)return;
    if(this.#now()>=this.#request.deadline){this.#failed(token);return;}
    const request=this.#take(token);if(!request)return;
    const op=request.operation;
    if(result.ok&&result.state==="AUTHENTICATED"&&!validRole(result.role)){
      // An authenticated response without a recognized role is not authority.
      this.#role=null;this.#roleSynchronizing=false;this.#confirmedAccess=false;this.#lastAuth=null;
      this.#runtime.stop();this.#state="UNAVAILABLE";this.#message="Session role not confirmed.";
      this.#failedResult(op,request.started);return;
    }
    const role=validRole(result.role)?result.role:null;
    if(op==="check"){
      if(!result.ok||(!authorized(result.state)&&result.state!=="AUTH_REQUIRED")){
        this.#failedResult(op,request.started);return;
      }
      this.#storageAvailable=result.state==="AUTH_REQUIRED"&&typeof result.storageAvailable==="boolean"
        ?result.storageAvailable:null;
      this.#cameraAvailability=result.state==="AUTH_REQUIRED"?publicCameras(result.cameraAvailability):null;
      this.#applyConfirmed(result.state,role);
    }else if(result.ok&&result.state===(op==="/logout"?"AUTH_REQUIRED":"AUTHENTICATED")&&
      (op==="/logout"||(op==="/login"&&role==="INSPECTOR")||(op==="/observe"&&role==="OBSERVER")||(op==="/developer"&&role==="DEVELOPER"))){
      this.#message="";this.#applyConfirmed(op==="/logout"?"AUTH_REQUIRED":"AUTHENTICATED",role);
    }else{
      this.#message=result.state==="PIN_LOCKED"?"Too many incorrect attempts. Retry after "+Math.ceil((result.retryAfter??900)/60)+" min.":
        result.state==="RETRY_LATER"?"Wait a moment and retry.":
        result.state==="AUTHORITY_UNAVAILABLE"?"System Command Hub unavailable. Wait for recovery and log in again.":
        result.state==="INSPECTOR_OCCUPIED"?"Another Inspector session is active. Use Observe if needed.":
        result.state==="OBSERVER_LIMIT"?"Observer limit reached.":
        result.state==="DEVELOPER_OCCUPIED"?"Another Developer session is active.":
        result.state==="DEVELOPER_REQUIRED"&&op==="/developer"?"Incorrect Developer PIN.":
        result.state==="SESSION_ACTIVE"?"A session is already active. Check connection or log out.":
        result.state==="SESSION_LIMIT"?"Development session limit reached.":
        result.state==="AUTH_REQUIRED"&&op==="/login"?"Incorrect PIN.":"Request not accepted.";
      if(op==="/logout")this.#state="UNAVAILABLE";
    }
    this.#emit();this.#scheduleCheck(false);
  }
  #applyConfirmed(state:SessionState,role:SessionRole|null):void {
    this.#state=state;this.#outageSince=null;this.#initialExhausted=false;
    if(state==="AUTH_REQUIRED"){
      if(this.#accessRejected||this.#logoutRequested)this.#message="";
      this.#role=null;this.#roleSynchronizing=false;this.#confirmedAccess=false;this.#lastAuth=null;this.#logoutRequested=false;this.#accessRejected=false;
      this.#allowReconfirm=false;this.#reconfirmReady=false;
      if(this.#runtime.status!=="STOPPED")this.#runtime.stop();return;
    }
    if(!authorized(state)||this.#logoutRequested)return;
    const changed=this.#role!==null&&this.#role!==role;
    this.#role=state==="AUTHENTICATED"?role:null;
    this.#lastAuth=state;
    // Cookie rotation/role change retires the old transport and its admitted records.
    if(changed){
      this.#roleSynchronizing=role==="DEVELOPER";
      this.#confirmedAccess=false;this.#accessRejected=false;this.#allowReconfirm=false;
      this.#runtime.stop();
    }
    if(this.#accessRejected&&!this.#allowReconfirm)return;
    this.#accessRejected=false;this.#allowReconfirm=false;this.#confirmedAccess=true;
    if(this.#runtime.status==="STOPPED"||this.#runtime.status==="AUTH_REQUIRED")this.#runtime.start();
  }
  #failed(token:symbol):void {
    const request=this.#take(token);if(!request)return;
    request.controller.abort();this.#failedResult(request.operation,request.started);
  }
  #failedResult(operation:Operation,started:number):void {
    this.#storageAvailable=null;this.#cameraAvailability=null;
    if(operation==="check"){
      this.#roleSynchronizing=false;this.#state="UNAVAILABLE";
      if(this.#outageSince===null)this.#outageSince=started;
      // Preserve last confirmed access and the running WSS context. Only an
      // authoritative AUTH_REQUIRED or explicit logout clears it.
    }else{
      this.#message="Request not confirmed. Checking connection…";
      if(operation==="/logout")this.#state="UNAVAILABLE";
    }
    this.#emit();this.#scheduleCheck(operation==="check");
  }
  #readyReconfirmation():boolean {
    return this.#runtime.status==="READY"&&this.#reconfirmReady&&
      this.#lastAuth==="AUTHENTICATED"&&this.#confirmedAccess&&!this.#accessRejected&&!this.#logoutRequested;
  }
  #scheduleCheck(failed:boolean):void {
    if(!this.#running||this.#request||this.#initialExhausted)return;
    if(this.#remaining()<=0){this.#exhausted();return;}
    if(this.#readyReconfirmation()){
      this.#arm(0,()=>this.#check());return;
    }
    // The existing authenticated State WSS validates the session on its own
    // heartbeat/receive/send path. No second HTTP timer while it is healthy.
    if(this.#runtime.status==="READY"&&this.#state==="AUTHENTICATED"&&
        this.#confirmedAccess&&!this.#accessRejected&&!this.#logoutRequested){
      this.#cancelTimer();return;
    }
    const elapsed=this.#outageSince===null?0:this.#now()-this.#outageSince;
    const delay=failed&&this.#finiteInitial()?(elapsed<10000?1000:3000):CHECK_INTERVAL_MS;
    this.#arm(Math.min(delay,this.#remaining()),()=>this.#check());
  }
}
