// One confirmed stream's read-only subscription adapter. The Runtime owns
// REST registry bootstrap, session/context replacement and reconnect/resync.
import { SubscriptionManager, type SubscriptionClass, type SubscriptionHandle,
  type TimerDriver } from "./subscriptionManager";
import { MAX_TIMER_MS, type DataSynchronization, type Group } from "./dataSynchronization";
import type { StateConnection, LinkSnapshot } from "./stateConnection";
import type { StateEnvelope, StateRequest } from "./stateProtocol";

export const ACK_TIMEOUT_MS = 3000;
export const SUBSCRIPTION_INTERVAL_MS = 100;
const STATIC_SNAPSHOT_TIMEOUT_MS = 5000;
export const RESYNC_TIMEOUT_MS = 15000;
const RESYNC_INTERVAL_MS = 1000;
type Timer = ReturnType<typeof setTimeout>;
const defaultTimers: TimerDriver = {schedule: (cb, ms) => setTimeout(cb, ms), cancel: t => clearTimeout(t)};
type Status = "IDLE" | "SYNCING" | "READY" | "FAILED" | "STOPPED";
type Failure = "ACK_TIMEOUT" | "STATIC_TIMEOUT" | "SEND_FAILED" | "PROTOCOL" | "SOURCE" | "LINK_LOST" | "RESYNC_TIMEOUT";
type Options = {maxConsumers: number; manager?: SubscriptionManager; now?: () => number; timers?: TimerDriver;
  initialLiveSnapshot?: boolean;
  onStatus?: (status: Status) => void};
type Confirmed = {interval: number | null; snapshotSeen: boolean; sourceUnavailable: boolean; snapshotDeadline: number | null};
type Pending = {group: string; requestId: string; active: boolean; interval: number | null; deadline: number};
const own = (value: object, key: string) => Object.prototype.hasOwnProperty.call(value, key);
const object = (value: unknown): value is Record<string, unknown> =>
  value !== null && typeof value === "object" && !Array.isArray(value);

export class WssDataTransport {
  readonly #connection: StateConnection;
  readonly #data: DataSynchronization;
  readonly #options: Options;
  readonly #now: () => number;
  readonly #timers: TimerDriver;
  readonly #stream: string;
  readonly #contextVersion: number;
  readonly #groups = new Map<string, Group>();
  readonly #manager: SubscriptionManager;
  readonly #ownsManager: boolean;
  #resync: {requestId: string; waiting: Set<string>; deadline: number} | null = null;
  #lastResyncAt = -Infinity;
  #confirmed = new Map<string, Confirmed>();
  #pending: Pending | null = null;
  #timer: Timer | null = null;
  #token: symbol | null = null;
  #nextSendAt = -Infinity;
  #requestNumber = 0;
  #status: Status = "IDLE";
  #failure: Failure | null = null;

  constructor(connection: StateConnection, data: DataSynchronization, options: Options) {
    const link = connection.snapshot;
    if (link.status !== "CONNECTED" || !link.streamId || !link.hello ||
        !data.matchesContext(link.hello.preview_generation, link.hello.registry_revision))
      throw new Error("State link/Registry not synchronized");
    if (!Number.isSafeInteger(options.maxConsumers) || options.maxConsumers <= 0)
      throw new Error("Explicit positive consumer bound required");
    this.#connection = connection; this.#data = data; this.#options = options;
    this.#now = options.now ?? (() => performance.now()); this.#timers = options.timers ?? defaultTimers;
    this.#stream = link.streamId;
    this.#contextVersion = data.contextVersion;
    for (const group of data.getGroups()) this.#groups.set(group.id, group);
    this.#ownsManager = !options.manager;
    this.#manager = options.manager ?? new SubscriptionManager([...this.#groups.values()].filter(g => g.mode !== "STATIC")
      .map(g => ({id:g.id,minIntervalMs:g.interval_ms,maxConsumers:options.maxConsumers})),
      () => this.#pump(), this.#timers);
  }
  get status(): Status { return this.#status; }
  get failure(): Failure | null { return this.#failure; }
  getStats() {
    return {confirmedGroups:this.#confirmed.size, pending:Number(this.#pending !== null),
      timer:Number(this.#timer !== null), resyncPending:this.#resync?.waiting.size ?? 0, ...this.#manager.getStats()};
  }
  acquire(group: string, category: SubscriptionClass, intervalMs: number | null): SubscriptionHandle {
    if (this.#status !== "READY") throw new Error("State data not synchronized");
    return this.#manager.acquire(group, category, intervalMs);
  }
  reconcile(): void { this.#pump(); }
  /** Explicit same-stream full snapshot of confirmed groups. No retry queue. */
  requestResync(): boolean {
    const now = this.#now();
    if (this.#status !== "READY" || !this.#current() || this.#pending || this.#resync ||
        !this.#confirmed.size || now < this.#nextSendAt || now-this.#lastResyncAt < RESYNC_INTERVAL_MS) return false;
    const requestId = "resync-" + (++this.#requestNumber);
    this.#resync = {requestId,waiting:new Set(this.#confirmed.keys()),deadline:now+RESYNC_TIMEOUT_MS};
    this.#lastResyncAt = now; this.#nextSendAt = now+SUBSCRIPTION_INTERVAL_MS;
    this.#arm(this.#resync.deadline);
    try {
      if (this.#connection.send(this.#stream,{type:"state.resync",payload:{request_id:requestId}})) { this.#pump(); return true; }
    } catch { /* No retry queue; uncertain scope is a failed stream. */ }
    this.#fail("SEND_FAILED"); return false;
  }
  #resolved(group: string): void {
    const resync = this.#resync;
    if (resync?.waiting.delete(group) && !resync.waiting.size) this.#resync = null;
  }
  #setStatus(status: Status): void {
    this.#status = status;
    try { this.#options.onStatus?.(status); } catch { console.error("WSS data status listener failed"); }
  }
  #active(): boolean { return this.#status === "SYNCING" || this.#status === "READY"; }
  #current(): boolean {
    const link = this.#connection.snapshot;
    return this.#data.contextVersion === this.#contextVersion &&
      link.status === "CONNECTED" && link.streamId === this.#stream && link.hello !== null &&
      this.#data.matchesContext(link.hello.preview_generation, link.hello.registry_revision);
  }

  start(): void {
    if (this.#status !== "IDLE") return;
    if (!this.#current()) { this.#fail("LINK_LOST"); return; }
    this.#setStatus("SYNCING");
    this.#pump();
  }
  // Runtime routes link changes and validated messages from StateConnection.
  // An old adapter is retired on loss; the next stream gets a new adapter.
  onLinkState(link: LinkSnapshot): void {
    if (this.#active() && (link.status !== "CONNECTED" || link.streamId !== this.#stream))
      this.#retire("FAILED","LINK_LOST");
  }
  stop(): void {
    if (this.#status === "STOPPED") return;
    const ownsLink = this.#data.contextVersion === this.#contextVersion &&
      this.#connection.snapshot.streamId === this.#stream;
    this.#retire("STOPPED",null);
    if (ownsLink && this.#connection.snapshot.streamId === this.#stream) this.#connection.stop();
  }
  #retire(status: Status, failure: Failure | null): void {
    const wasActive = this.#active();
    this.#failure = failure;
    this.#status = status; // Disable demand callbacks before clearing.
    this.#cancelTimer();
    this.#pending = null; this.#resync = null; this.#confirmed.clear();
    if (this.#ownsManager) this.#manager.reset();
    if (wasActive) for (const group of this.#groups.values()) {
      if (this.#status !== status || this.#data.contextVersion !== this.#contextVersion) break;
      if (group.mode !== "STATIC") this.#data.markLost(group.id);
    }
    if (this.#status === status) this.#setStatus(status);
  }
  #fail(failure: Failure): void {
    if (this.#status === "FAILED" || this.#status === "STOPPED") return;
    this.#retire("FAILED",failure);
    this.#connection.reconnect(this.#stream);
  }
  #cancelTimer(): void {
    this.#token = null;
    if (this.#timer !== null) this.#timers.cancel(this.#timer);
    this.#timer = null;
  }
  #arm(at: number): void {
    this.#cancelTimer();
    at = Math.min(at,this.#resync?.deadline ?? Infinity);
    const token = Symbol();
    this.#token = token;
    this.#timer = this.#timers.schedule(() => {
      if (this.#token !== token || !this.#active()) return;
      this.#timer = null; this.#token = null;
      this.#pump();
    },Math.max(0,Math.ceil(at-this.#now())));
  }
  #expired(): boolean {
    const now = this.#now();
    if (this.#resync && now >= this.#resync.deadline) { this.#fail("RESYNC_TIMEOUT"); return true; }
    if (this.#pending && now >= this.#pending.deadline) { this.#fail("ACK_TIMEOUT"); return true; }
    for (const c of this.#confirmed.values())
      if (c.snapshotDeadline !== null && now >= c.snapshotDeadline) { this.#fail("STATIC_TIMEOUT"); return true; }
    return false;
  }
  #pump(): void {
    if (!this.#active()) return;
    if (!this.#current()) { this.#fail("LINK_LOST"); return; }
    if (this.#expired()) return;
    this.#cancelTimer();
    if (this.#pending) { this.#arm(this.#pending.deadline); return; }
    // Static fixture first; the mounted Runtime then obtains a baseline from all permitted LIVE groups.
    if (this.#status === "SYNCING") {
      for (const group of this.#groups.values()) {
        if (group.mode !== "STATIC") continue;
        const c = this.#confirmed.get(group.id);
        if (!c) { this.#dispatch(group.id,true,null); return; }
        if (!c.snapshotSeen) { this.#arm(c.snapshotDeadline!); return; }
      }
    }
    const wanted = new Map<string, number | null>();
    for (const item of this.#manager.getPlan())
      wanted.set(item.group,item.intervalMs === null ? null : Math.min(item.intervalMs,MAX_TIMER_MS));
    // One temporary bootstrap scope per stream, determined by the authorized
    // Registry, not HUD navigation or a hard-coded list of subsystems. Existing
    // consumers keep their rates; unneeded groups use their registered interval.
    // Once READY, reconcile only actual demand; no permanent background polling.
    if (this.#status === "SYNCING" && this.#options.initialLiveSnapshot)
      for (const group of this.#groups.values())
        if (group.mode !== "STATIC" && !wanted.has(group.id))
          wanted.set(group.id,group.interval_ms === null ? null : Math.min(group.interval_ms,MAX_TIMER_MS));
    // Remove obsolete groups first. Only the current plan matters, never history.
    for (const [group,c] of this.#confirmed)
      if (this.#groups.get(group)?.mode !== "STATIC" && !wanted.has(group)) { this.#dispatch(group,false,null); return; }
    for (const [group,interval] of wanted)
      if (this.#confirmed.get(group)?.interval !== interval) { this.#dispatch(group,true,interval); return; }
    if (this.#status === "SYNCING" && [...wanted.keys()].every(group => {
      const c = this.#confirmed.get(group);
      return c?.snapshotSeen || c?.sourceUnavailable;
    })) {
      this.#setStatus("READY");
      this.#pump(); // Status callback may synchronously acquire or stop.
      return;
    }
    if (this.#resync) this.#arm(this.#resync.deadline);
  }
  #dispatch(group: string, active: boolean, interval: number | null): void {
    const now = this.#now();
    if (now < this.#nextSendAt) { this.#arm(this.#nextSendAt); return; }
    const requestId = "sub-" + (++this.#requestNumber);
    const request: StateRequest = active
      ? {type:"state.subscribe",payload:{group,interval_ms:interval,request_id:requestId}}
      : {type:"state.unsubscribe",payload:{group,request_id:requestId}};
    this.#pending = {group,requestId,active,interval,deadline:now+ACK_TIMEOUT_MS};
    this.#nextSendAt = now + SUBSCRIPTION_INTERVAL_MS;
    this.#arm(this.#pending.deadline);
    try { if (!this.#connection.send(this.#stream,request)) this.#fail("SEND_FAILED"); }
    catch { this.#fail("SEND_FAILED"); }
  }

  receive(message: StateEnvelope): void {
    if (!this.#active()) return;
    if (!this.#current() || message.stream_id !== this.#stream) { this.#fail("PROTOCOL"); return; }
    if (this.#expired()) return;
    try {
      switch (message.type) {
        case "state.hello": case "state.heartbeat": return;
        case "state.subscription": this.#ack(message.payload); break;
        case "state.snapshot": case "state.delta": case "state.event": this.#sample(message); break;
        case "state.error": this.#error(message.payload); break;
        default: this.#fail("PROTOCOL");
      }
    } catch { this.#fail("PROTOCOL"); }
  }
  #ack(p: Record<string,unknown>): void {
    const pending = this.#pending;
    if (!pending || p.request_id !== pending.requestId || p.group !== pending.group ||
        p.active !== pending.active || p.mode !== this.#groups.get(pending.group)?.mode ||
        p.interval_ms !== pending.interval) { this.#fail("PROTOCOL"); return; }
    this.#pending = null;
    if (pending.active) {
      const previous = this.#confirmed.get(pending.group);
      this.#confirmed.set(pending.group,{interval:pending.interval,snapshotSeen:previous?.snapshotSeen ?? false,
        sourceUnavailable:previous?.sourceUnavailable ?? false, snapshotDeadline:this.#groups.get(pending.group)?.mode === "STATIC" && !previous?.snapshotSeen ? this.#now()+STATIC_SNAPSHOT_TIMEOUT_MS : null});
    } else { this.#confirmed.delete(pending.group); this.#resolved(pending.group); }
    this.#pump();
  }
  #sample(message: StateEnvelope): void {
    const p = message.payload, group = p.group;
    if (typeof group !== "string") { this.#fail("PROTOCOL"); return; }
    const correlated = own(p,"request_id");
    if (correlated && (message.type !== "state.snapshot" || p.request_id !== this.#resync?.requestId ||
        !this.#resync?.waiting.has(group))) { this.#fail("PROTOCOL"); return; }
    const c = this.#confirmed.get(group);
    if (!c || (message.type !== "state.snapshot" && (!c.snapshotSeen || this.#groups.get(group)?.mode === "STATIC"))) {
      this.#fail("PROTOCOL"); return;
    }
    const previous = this.#data.getSampleSequence(group);
    if (message.type === "state.snapshot" && typeof p.sample_sequence === "number" &&
        p.sample_sequence < previous) { this.#fail("PROTOCOL"); return; }
    const accepted = message.type === "state.event" ? this.#data.acceptFreshness(group,p) : this.#data.accept(group,p,null);
    if (!this.#active()) return; // A Store listener may stop the owning context.
    if (!this.#current()) { this.#fail("LINK_LOST"); return; }
    // New activation may receive an already-known cached LIVE sample; the
    // stream baseline exists but shared freshness/cursor must not revive it.
    if (message.type === "state.snapshot") {
      if (this.#groups.get(group)?.mode === "STATIC" && !c.snapshotSeen && !accepted && previous === 0) { this.#fail("SOURCE"); return; }
      c.snapshotSeen = true; c.snapshotDeadline = null;
    }
    if (accepted) c.sourceUnavailable = false;
    if (correlated) this.#resolved(group);
    this.#pump();
  }
  #error(p: Record<string,unknown>): void {
    if (!object(p.error) || typeof p.error.code !== "string" || typeof p.error.message !== "string" ||
        p.error.code !== "DATA_UNAVAILABLE" || typeof p.group !== "string") {
      this.#fail("PROTOCOL"); return;
    }
    const correlated = own(p.error,"request_id");
    if (correlated && (p.error.request_id !== this.#resync?.requestId || !this.#resync?.waiting.has(p.group))) {
      this.#fail("PROTOCOL"); return;
    }
    const group = this.#confirmed.get(p.group);
    if (!group) { this.#fail("PROTOCOL"); return; }
    if (this.#groups.get(p.group)?.mode === "STATIC") { this.#fail("SOURCE"); return; }
    group.sourceUnavailable = true;
    this.#data.markLost(p.group);
    if (correlated) this.#resolved(p.group);
    this.#pump();
  }
}
