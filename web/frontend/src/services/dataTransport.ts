// Read-only preview transport. No role/lease, command dispatch or screen ownership.
import { SubscriptionManager, type SubscriptionClass, type SubscriptionHandle,
  type SubscriptionChange, type TimerDriver } from "./subscriptionManager";
import type { WebStateStore } from "../store/webStateStore";
import { DataSynchronization, MAX_TIMER_MS, ResyncRequired, parseRegistry, positive,
  type Group } from "./dataSynchronization";

const PREFIX = "/api/v1/development/data/";
const TIMEOUT_MS = 2500;
const SYNC_RETRY_MS = 2000;
type Timer = ReturnType<typeof setTimeout>;
export type TransportStatus = "STOPPED" | "SYNCING" | "READY" | "UNAVAILABLE" | "AUTH_REQUIRED";
type SyncStage = "REGISTRY_HTTP" | "REGISTRY_GROUPS" | "REGISTRY_STORE" |
  "FIXTURE_HTTP" | "FIXTURE_STORE" | "SUBSCRIPTION_SETUP";
export type SyncFailure = Readonly<{stage:SyncStage; kind:string}>;
type Poll = { group: Group; interval: number | null; timer: Timer | null;
  request: AbortController | null; token: number };
type Options = { maxConsumers: number; fetch?: typeof fetch; now?: () => number;
  timers?: TimerDriver; onStatus?: (status: TransportStatus) => void };

class AccessLost extends Error {}
// Browser timer APIs must not be called with the TimerDriver object as receiver.
const timersDefault: TimerDriver = { schedule: (cb, ms) => setTimeout(cb, ms), cancel: timer => clearTimeout(timer) };
/** One instance per Store. The owning application explicitly confirms access via start().
 * A generation/revision change clears the old context; consumers reacquire on READY.
 */
export class DataTransport {
  #data: DataSynchronization;
  #options: Options;
  #fetch: typeof fetch;
  #now: () => number;
  #timers: TimerDriver;
  #status: TransportStatus = "STOPPED";
  #syncFailure: SyncFailure | null = null;
  #epoch = 0;
  #manager: SubscriptionManager | null = null;
  #groups = new Map<string, Poll>();
  #syncRequest: AbortController | null = null;
  #retry: Timer | null = null;

  constructor(store: WebStateStore, options: Options) {
    if (!positive(options.maxConsumers)) throw new Error("Explicit positive consumer bound required");
    this.#options = options;
    this.#fetch = options.fetch ?? ((input, init) => fetch(input, init));
    this.#now = options.now ?? (() => performance.now());
    this.#timers = options.timers ?? timersDefault;
    this.#data = new DataSynchronization(store, this.#now, this.#timers);
  }

  get status(): TransportStatus { return this.#status; }
  get syncFailure(): SyncFailure | null { return this.#syncFailure; }
  #setStatus(status: TransportStatus) {
    if (this.#status === status) return;
    this.#status = status;
    try { this.#options.onStatus?.(status); }
    catch (error) { console.error("Data transport status listener failed", error); }
  }
  getStats() {
    return { status: this.#status, groups: this.#groups.size,
      activeGroups: [...this.#groups.values()].filter(g => g.interval !== null).length,
      inFlight: Number(this.#syncRequest !== null) + [...this.#groups.values()].filter(g => g.request !== null).length,
      freshnessDeadlines: this.#data.freshnessDeadlines };
  }
  /** Duration of the latest accepted snapshot request, not robot link latency. */
  getGroupRequestMs(group: string): number | null { return this.#data.getGroupRequestMs(group); }
  acquire(group: string, category: SubscriptionClass, intervalMs: number): SubscriptionHandle {
    if (this.#status !== "READY" || !this.#manager) throw new Error("Transport not synchronized");
    return this.#manager.acquire(group, category, intervalMs);
  }

  start(): void {
    this.#syncFailure = null;
    this.#clear();
    void this.#sync(this.#epoch);
  }
  stop(): void {
    this.#syncFailure = null;
    this.#clear();
    this.#setStatus("STOPPED");
  }
  #clear(): void {
    this.#epoch++;
    const manager = this.#manager;
    this.#manager = null;
    // Invalidate all callbacks before cancel/abort; old responses cannot write.
    for (const p of this.#groups.values()) this.#cancel(p);
    this.#groups.clear();
    manager?.reset();
    this.#syncRequest?.abort();
    this.#syncRequest = null;
    if (this.#retry !== null) this.#timers.cancel(this.#retry);
    this.#retry = null;
    this.#data.reset();
  }

  async #read(path: string, controller: AbortController): Promise<{body: unknown; elapsed: number}> {
    const started = this.#now();
    let timer: Timer | null = null;
    let onAbort: (() => void) | null = null;
    try {
      const canceled = new Promise<never>((_, reject) => {
        onAbort = () => reject(new Error("Data request aborted"));
        controller.signal.addEventListener("abort", onAbort, { once: true });
        if (controller.signal.aborted) onAbort();
        else timer = this.#timers.schedule(() => controller.abort(), TIMEOUT_MS);
      });
      const request = async () => {
        const response = await this.#fetch(PREFIX + path, { method: "GET", signal: controller.signal,
          cache: "no-store", credentials: "same-origin" });
        if (response.status === 401 || response.status === 403) throw new AccessLost();
        if (!response.ok) throw new Error("Data source unavailable: " + response.status);
        return response.json() as Promise<unknown>;
      };
      const body = await Promise.race([request(), canceled]);
      return { body, elapsed: Math.max(0, this.#now() - started) };
    } finally {
      if (timer !== null) this.#timers.cancel(timer);
      if (onAbort) controller.signal.removeEventListener("abort", onAbort);
    }
  }

  async #sync(epoch: number): Promise<void> {
    this.#setStatus("SYNCING");
    if (this.#epoch !== epoch) return;
    const controller = new AbortController();
    this.#syncRequest = controller;
    let stage:SyncStage = "REGISTRY_HTTP";
    try {
      const {body} = await this.#read("registry", controller);
      if (epoch !== this.#epoch) return;
      stage = "REGISTRY_GROUPS";
      const raw = parseRegistry(body);
      const groups = raw.groups;
      stage = "REGISTRY_STORE";
      this.#data.initialize(raw);
      if (epoch !== this.#epoch) return;
      for (const group of groups)
        this.#groups.set(group.id, {group, interval: null, timer: null, request: null, token: 0});
      // Static fixtures are fetched exactly once per successful synchronization.
      for (const p of this.#groups.values()) {
        if (p.group.mode !== "STATIC") continue;
        stage = "FIXTURE_HTTP";
        const {body, elapsed} = await this.#read("snapshot/" + p.group.id, controller);
        if (epoch !== this.#epoch) return;
        stage = "FIXTURE_STORE";
        this.#data.accept(p.group.id, body, elapsed);
        if (epoch !== this.#epoch) return;
      }
      stage = "SUBSCRIPTION_SETUP";
      this.#manager = new SubscriptionManager(groups.filter(g => g.mode === "PERIODIC").map(g => ({
        id: g.id, minIntervalMs: g.interval_ms!, maxConsumers: this.#options.maxConsumers
      })), change => this.#demand(change), this.#timers);
      this.#syncRequest = null;
      this.#syncFailure = null;
      this.#setStatus("READY");
    } catch (error) {
      if (epoch !== this.#epoch) return;
      this.#clear();
      if (error instanceof AccessLost) {
        this.#syncFailure = null;
        this.#setStatus("AUTH_REQUIRED");
        return;
      }
      // Preserve only bounded diagnostic metadata across retries; no response body
      // or session information. Repeated identical failures do not spam the console.
      const kind = error instanceof TypeError ? "TypeError" :
        error instanceof SyntaxError ? "SyntaxError" :
        error instanceof ResyncRequired ? "ResyncRequired" : "Error";
      const changed = this.#syncFailure?.stage !== stage || this.#syncFailure?.kind !== kind;
      this.#syncFailure = Object.freeze({stage,kind});
      if (changed) console.warn("Preview data synchronization failed", stage, kind);
      const next = this.#epoch;
      this.#setStatus("UNAVAILABLE");
      if (next !== this.#epoch) return;
      this.#retry = this.#timers.schedule(() => {
        if (next !== this.#epoch) return;
        this.#retry = null;
        void this.#sync(next);
      }, SYNC_RETRY_MS);
    }
  }

  #cancel(p: Poll): void {
    p.token++;
    p.interval = null;
    if (p.timer !== null) this.#timers.cancel(p.timer);
    p.timer = null;
    // Retain the in-flight slot until its finally block, even after abort.
    p.request?.abort();
  }
  #demand(change: SubscriptionChange): void {
    const p = this.#groups.get(change.group);
    if (!p) return;
    if (change.type === "unsubscribe") { this.#cancel(p); return; }
    if (change.intervalMs === null) throw new Error("Event group requires WSS");
    p.interval = Math.min(change.intervalMs, MAX_TIMER_MS);
    if (p.timer !== null) this.#timers.cancel(p.timer);
    p.timer = null;
    if (!p.request) this.#schedule(p, change.type === "subscribe" ? 0 : p.interval);
  }
  #schedule(p: Poll, delay: number): void {
    const epoch = this.#epoch, token = p.token;
    if (p.interval === null || p.request || p.timer !== null) return;
    const timer = this.#timers.schedule(() => {
      if (epoch !== this.#epoch || token !== p.token || p.timer !== timer) return;
      p.timer = null;
      void this.#poll(p, epoch, token);
    }, delay);
    p.timer = timer;
  }
  async #poll(p: Poll, epoch: number, token: number): Promise<void> {
    if (p.interval === null || p.request) return;
    const controller = new AbortController();
    p.request = controller;
    try {
      const {body, elapsed} = await this.#read("snapshot/" + p.group.id, controller);
      if (epoch !== this.#epoch || token !== p.token) return;
      this.#data.accept(p.group.id, body, elapsed);
    } catch (error) {
      if (epoch !== this.#epoch || token !== p.token) return;
      if (error instanceof AccessLost) {
        this.#clear(); this.#setStatus("AUTH_REQUIRED");
      } else if (error instanceof ResyncRequired) {
        this.#clear(); void this.#sync(this.#epoch);
      } else this.#data.markLost(p.group.id);
    } finally {
      if (p.request === controller) p.request = null;
      if (epoch === this.#epoch && p.interval !== null)
        this.#schedule(p, token === p.token ? p.interval : 0);
    }
  }
}
