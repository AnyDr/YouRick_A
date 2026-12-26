// Isolated Preview State lifecycle. Application session owner alone grants/
// revokes start/stop; no login loop, control authority or mounted HUD wiring.
import { StateConnection, type LinkSnapshot, type PreviewHello } from "./stateConnection";
import { WssDataTransport } from "./wssDataTransport";
import { DataSynchronization, parseRegistry, liveGroupsForIds } from "./dataSynchronization";
import { decodeRestMessage } from "./stateProtocol";
import { SubscriptionManager, type SubscriptionClass, type SubscriptionHandle, type TimerDriver } from "./subscriptionManager";
import type { WebStateStore } from "../store/webStateStore";

const REGISTRY_TIMEOUT_MS = 2500;
const SYNC_TIMEOUT_MS = 15000;
const SYNC_RETRY_MS = 2000;
type Timer = ReturnType<typeof setTimeout>;
const defaultTimers: TimerDriver = {schedule:(cb,ms)=>setTimeout(cb,ms),cancel:t=>clearTimeout(t)};
export type RuntimeStatus = "STOPPED" | "CONNECTING" | "SYNCING" | "READY" | "RECOVERING" | "RETRY_REQUIRED" | "AUTH_REQUIRED";
type Failure = "REGISTRY" | "CONTEXT" | "SUBSCRIPTION" | "SYNC_TIMEOUT" | null;
type Options = {origin: string; maxConsumers: number; now?: () => number; timers?: TimerDriver;
  fetch?: typeof fetch; createSocket?: ConstructorParameters<typeof StateConnection>[0]["createSocket"];
  onStatus?: (status: RuntimeStatus) => void};
class AccessLost extends Error {}
const sameHello = (a: PreviewHello | null,b: PreviewHello) =>
  a !== null && a.boot_id === b.boot_id && a.preview_generation === b.preview_generation &&
  a.registry_revision === b.registry_revision;

export class WssStateRuntime {
  readonly #options: Options;
  readonly #now: () => number;
  readonly #timers: TimerDriver;
  readonly #fetch: typeof fetch;
  readonly #data: DataSynchronization;
  readonly #connection: StateConnection;
  #manager: SubscriptionManager | null = null;
  #adapter: WssDataTransport | null = null;
  #identity: PreviewHello | null = null;
  #stream: string | null = null;
  #running = false;
  #operational = false;
  #contextReady = false;
  #epoch = 0;
  #status: RuntimeStatus = "STOPPED";
  #failure: Failure = null;
  #syncAttempts = 0;
  #syncPaused = false;
  #request: AbortController | null = null;
  #timer: Timer | null = null;
  #timerToken: symbol | null = null;
  #deadline: number | null = null;

  constructor(store: WebStateStore,options: Options) {
    if (!Number.isSafeInteger(options.maxConsumers) || options.maxConsumers <= 0)
      throw new Error("Explicit positive consumer bound required");
    this.#options=options; this.#now=options.now??(()=>performance.now());
    this.#timers=options.timers??defaultTimers; this.#fetch=options.fetch??((input,init)=>fetch(input,init));
    this.#data=new DataSynchronization(store,this.#now,this.#timers);
    this.#connection=new StateConnection({origin:options.origin,createSocket:options.createSocket,
      now:this.#now,timers:this.#timers,onState:link=>this.#linkChanged(link),
      onMessage:message=>this.#adapter?.receive(message)});
  }
  get status(): RuntimeStatus { return this.#status; }
  get failure(): Failure { return this.#failure; }
  get link(): LinkSnapshot { return this.#connection.snapshot; }
  get revision(): number { return this.#data.contextVersion; }
  get demandAvailable(): boolean { return this.#manager !== null && this.#contextReady; }
  get retryAvailable(): boolean {
    return this.#running && ((this.#status === "RETRY_REQUIRED" && this.#syncPaused && this.#timer === null) ||
      (!this.#syncPaused && this.#connection.snapshot.retryAvailable));
  }
  getStats() {
    return {subscriptions:this.#manager?.getStats()??null,adapter:this.#adapter?.getStats()??null,
      registryInFlight:Number(this.#request!==null),timer:Number(this.#timer!==null)};
  }
  getGroupRequestMs(group: string): number | null { return this.#data.getGroupRequestMs(group); }
  acquire(group: string,category: SubscriptionClass,intervalMs: number | null): SubscriptionHandle {
    // Existing handles survive outage; once established, allow screens to change
    // demand offline. New context has no handle until synchronized.
    if (!this.#manager || !this.#contextReady)
      throw new Error("State not synchronized");
    return this.#manager.acquire(group,category,intervalMs);
  }
  acquireIds(ids: readonly string[],category: SubscriptionClass): SubscriptionHandle[] {
    if (!this.#manager || !this.#contextReady) throw new Error("State not synchronized");
    const handles: SubscriptionHandle[] = [];
    try {
      for (const group of liveGroupsForIds(this.#data.getGroups(),ids))
        handles.push(this.#manager.acquire(group.id,category,group.interval_ms));
      return handles;
    } catch (error) {
      handles.forEach(handle=>handle.release());
      throw error;
    }
  }
  resync(): boolean { return this.#status==="READY" && (this.#adapter?.requestResync()??false); }
  #setStatus(status: RuntimeStatus): void {
    this.#status=status;
    try { this.#options.onStatus?.(status); } catch { console.error("WSS Runtime status listener failed"); }
  }
  #cancelTimer(): void {
    this.#timerToken=null;this.#deadline=null;
    if(this.#timer!==null)this.#timers.cancel(this.#timer);
    this.#timer=null;
  }
  #arm(delay: number,callback:()=>void): void {
    this.#cancelTimer();
    const token=Symbol(),epoch=this.#epoch;
    this.#timerToken=token;this.#deadline=this.#now()+delay;
    this.#timer=this.#timers.schedule(()=>{
      if(!this.#running||epoch!==this.#epoch||this.#timerToken!==token)return;
      this.#timer=null;this.#timerToken=null;this.#deadline=null;callback();
    },delay);
  }
  #cancelBootstrap(): void {
    this.#stream=null;
    const request=this.#request;this.#request=null;request?.abort();
    this.#cancelTimer();
  }
  #resetData(): void {
    const manager=this.#manager; this.#manager=null;
    this.#identity=null;this.#contextReady=false;
    manager?.reset(); this.#data.reset();
  }

  start(): void {
    if(this.#running)return;
    this.#running=true;this.#epoch++;this.#operational=false;this.#syncPaused=false;
    this.#syncAttempts=0;this.#failure=null;this.#setStatus("CONNECTING");
    if(this.#running)this.#connection.start();
  }
  stop(): void { this.#end("STOPPED"); }
  #end(status: "STOPPED"|"AUTH_REQUIRED"): void {
    this.#running=false;this.#epoch++;this.#syncPaused=false;this.#syncAttempts=0;this.#failure=null;
    this.#operational=false;this.#cancelBootstrap();
    const adapter=this.#adapter;this.#adapter=null;adapter?.stop();
    this.#connection.stop();this.#resetData();this.#setStatus(status);
  }
  retry(): boolean {
    if(!this.retryAvailable)return false;
    if(this.#syncPaused){
      this.#syncAttempts=0;this.#resumeSync();return true;
    }
    return this.#connection.retry();
  }
  #resumeSync(): void {
    if(!this.#running)return;
    this.#syncPaused=false;
    this.#setStatus(this.#operational?"RECOVERING":"CONNECTING");
    if(this.#running)this.#connection.start(this.#operational?"OPERATIONAL":"INITIAL");
  }

  #linkChanged(link: LinkSnapshot): void {
    if(!this.#running||this.#syncPaused)return;
    if(link.status==="CONNECTED"&&link.hello&&link.streamId){
      if(this.#stream===link.streamId)return; // markOperational notification.
      this.#cancelBootstrap();
      this.#stream=link.streamId;
      this.#setStatus("SYNCING");
      if(this.#running&&this.#stream===link.streamId)void this.#bootstrap(link.streamId,link.hello);
      return;
    }
    const adapter=this.#adapter;this.#adapter=null;
    this.#cancelBootstrap();adapter?.onLinkState(link);
    if(!this.#running||this.#syncPaused)return;
    this.#setStatus(link.status==="RETRY_REQUIRED"?"RETRY_REQUIRED":this.#operational?"RECOVERING":"CONNECTING");
  }
  #current(stream: string,epoch: number): boolean {
    return this.#running&&!this.#syncPaused&&epoch===this.#epoch&&this.#stream===stream&&
      this.#connection.snapshot.streamId===stream;
  }
  async #bootstrap(stream: string,hello: PreviewHello): Promise<void> {
    const epoch=this.#epoch;
    let stage: Failure="REGISTRY";
    const controller=new AbortController();this.#request=controller;
    // Separate bounded Registry and subscription-baseline phases.
    this.#arm(REGISTRY_TIMEOUT_MS,()=>this.#syncFailed("REGISTRY"));
    try {
      if(!sameHello(this.#identity,hello)){
        this.#resetData();
        if(!this.#current(stream,epoch))return;
      }
      const response=await this.#fetch("/api/v1/registry",{method:"GET",credentials:"same-origin",cache:"no-store",signal:controller.signal});
      if(!this.#current(stream,epoch))return;
      if(this.#deadline!==null&&this.#now()>=this.#deadline){this.#syncFailed("REGISTRY");return;}
      if(response.status===401||response.status===403)throw new AccessLost();
      if(!response.ok)throw Error("Registry unavailable");
      const text=await response.text();
      if(!this.#current(stream,epoch))return;
      if(this.#deadline!==null&&this.#now()>=this.#deadline){this.#syncFailed("REGISTRY");return;}
      const raw=parseRegistry(decodeRestMessage(text,"rest.registry").payload);
      stage="CONTEXT";
      if(raw.preview_generation!==hello.preview_generation||raw.registry.registry_revision!==hello.registry_revision)
        throw Error("Hello/Registry mismatch");
      if(this.#identity){
        if(!this.#data.matchesRegistry(raw)){
          // Keep the last confirmed metadata/cursors (LIVE already lost) so
          // another retry cannot admit conflicting metadata under the same identity.
          throw Error("Registry changed without identity change");
        }
      } else {
        this.#data.initialize(raw);
        if(!this.#current(stream,epoch))return;
        this.#identity=hello;
        this.#manager=new SubscriptionManager(this.#data.getGroups().filter(g=>g.mode!=="STATIC")
          .map(g=>({id:g.id,minIntervalMs:g.interval_ms,maxConsumers:this.#options.maxConsumers})),
          ()=>this.#adapter?.reconcile(),this.#timers);
      }
      this.#request=null;stage="SUBSCRIPTION";
      let adapter: WssDataTransport;
      adapter=new WssDataTransport(this.#connection,this.#data,{maxConsumers:this.#options.maxConsumers,
        manager:this.#manager!,initialLiveSnapshot:true,now:this.#now,timers:this.#timers,onStatus:status=>{
          if(this.#adapter!==adapter||!this.#current(stream,epoch))return;
          if(status==="READY"){
            if(this.#deadline!==null&&this.#now()>=this.#deadline){this.#syncFailed("SYNC_TIMEOUT");return;}
            this.#cancelTimer();this.#syncAttempts=0;this.#failure=null;this.#operational=true;this.#contextReady=true;
            this.#connection.markOperational();this.#setStatus("READY");
          }else if(status==="FAILED"&&adapter.failure!=="LINK_LOST"&&this.#status==="SYNCING"){
            this.#syncFailed("SUBSCRIPTION");
          }
        }});
      this.#adapter=adapter;
      this.#arm(SYNC_TIMEOUT_MS,()=>this.#syncFailed("SYNC_TIMEOUT"));
      adapter.start();
    }catch(error){
      if(!this.#current(stream,epoch))return;
      if(error instanceof AccessLost)this.#end("AUTH_REQUIRED");
      else this.#syncFailed(stage??"REGISTRY");
    }
  }
  #syncFailed(failure: Exclude<Failure,null>): void {
    if(!this.#running||this.#syncPaused)return;
    this.#syncPaused=true;this.#failure=failure;this.#cancelBootstrap();
    const adapter=this.#adapter;this.#adapter=null;adapter?.stop();
    this.#connection.stop();
    if(!this.#running)return;
    if(this.#syncAttempts++===0){
      this.#arm(SYNC_RETRY_MS,()=>this.#resumeSync());
      this.#setStatus("SYNCING");
    }else this.#setStatus("RETRY_REQUIRED");
  }
}
