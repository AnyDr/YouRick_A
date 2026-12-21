// Read-only preview transport. No role/lease, command dispatch or screen ownership.
import { SubscriptionManager, type SubscriptionClass, type SubscriptionHandle,
  type SubscriptionChange, type TimerDriver } from "./subscriptionManager";
import type { DataRegistry, DataRecord, SourceAssignments, WebStateStore } from "../store/webStateStore";

const PREFIX = "/api/v1/development/data/";
const TIMEOUT_MS = 2500;
const SYNC_RETRY_MS = 2000;
const MAX_TIMER_MS = 2147483647;
type Timer = ReturnType<typeof setTimeout>;
export type TransportStatus = "STOPPED" | "SYNCING" | "READY" | "UNAVAILABLE" | "AUTH_REQUIRED";
type SyncStage = "REGISTRY_HTTP" | "REGISTRY_GROUPS" | "REGISTRY_STORE" |
  "FIXTURE_HTTP" | "FIXTURE_STORE" | "SUBSCRIPTION_SETUP";
export type SyncFailure = Readonly<{stage:SyncStage; kind:string}>;
type Group = { id: string; mode: "PERIODIC" | "STATIC"; interval_ms: number | null; data_ids: string[] };
type RegistryResponse = { preview_generation: string; registry: DataRegistry;
  assignments: SourceAssignments; groups: Group[] };
type Snapshot = { preview_generation: string; registry_revision: number; group: string;
  sample_sequence: number; records: DataRecord[] };
type Poll = { group: Group; sequence: number; requestMs: number | null; interval: number | null; timer: Timer | null;
  request: AbortController | null; token: number };
type Options = { maxConsumers: number; fetch?: typeof fetch; now?: () => number;
  timers?: TimerDriver; onStatus?: (status: TransportStatus) => void };

class AccessLost extends Error {}
class ResyncRequired extends Error {}
// Browser timer APIs must not be called with the TimerDriver object as receiver.
const timersDefault: TimerDriver = { schedule: (cb, ms) => setTimeout(cb, ms), cancel: timer => clearTimeout(timer) };
const positive = (n: unknown): n is number => typeof n === "number" && Number.isSafeInteger(n) && n > 0;
const object = (v: unknown): v is Record<string, unknown> => v !== null && typeof v === "object" && !Array.isArray(v);

function groupsFrom(raw: RegistryResponse): Group[] {
  if (!object(raw) || typeof raw.preview_generation !== "string" || !raw.preview_generation ||
      !object(raw.registry) || !Array.isArray(raw.registry.parameters) ||
      !object(raw.assignments) || !Array.isArray(raw.groups)) throw new Error("Invalid registry envelope");
  const entries = new Map(raw.registry.parameters.map(e => [e.id, e]));
  const ids = new Set<string>(), names = new Set<string>();
  for (const g of raw.groups) {
    if (!object(g) || typeof g.id !== "string" || !/^[a-z][a-z0-9_]*$/.test(g.id) ||
        names.has(g.id) || !Array.isArray(g.data_ids) || !g.data_ids.length ||
        (g.mode !== "STATIC" && g.mode !== "PERIODIC") ||
        (g.mode === "STATIC" ? g.interval_ms !== null : !positive(g.interval_ms) || g.interval_ms > MAX_TIMER_MS))
      throw new Error("Invalid group definition");
    names.add(g.id);
    for (const id of g.data_ids) {
      const entry = entries.get(id);
      if (!entry || ids.has(id) || raw.assignments[id] !== (g.mode === "STATIC" ? "TEST" : "LIVE") ||
          (g.mode === "PERIODIC" && (entry.update_policy !== "PERIODIC" ||
            entry.update_interval_ms !== g.interval_ms || !positive(entry.freshness_limit_ms))))
        throw new Error("Invalid group membership");
      ids.add(id);
    }
  }
  for (const id of entries.keys())
    if (raw.assignments[id] !== null && !ids.has(id)) throw new Error("Missing assigned group member");
  return raw.groups;
}

/** One instance per Store. The owning application explicitly confirms access via start().
 * A generation/revision change clears the old context; consumers reacquire on READY.
 */
export class DataTransport {
  #store: WebStateStore;
  #options: Options;
  #fetch: typeof fetch;
  #now: () => number;
  #timers: TimerDriver;
  #status: TransportStatus = "STOPPED";
  #syncFailure: SyncFailure | null = null;
  #epoch = 0;
  #manager: SubscriptionManager | null = null;
  #groups = new Map<string, Poll>();
  #generation = "";
  #revision = 0;
  #syncRequest: AbortController | null = null;
  #retry: Timer | null = null;
  #freshness: Timer | null = null;
  #deadlines = new Map<string, number>();
  #limits = new Map<string, number>();

  constructor(store: WebStateStore, options: Options) {
    if (!positive(options.maxConsumers)) throw new Error("Explicit positive consumer bound required");
    this.#store = store;
    this.#options = options;
    this.#fetch = options.fetch ?? ((input, init) => fetch(input, init));
    this.#now = options.now ?? (() => performance.now());
    this.#timers = options.timers ?? timersDefault;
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
      freshnessDeadlines: this.#deadlines.size };
  }
  /** Duration of the latest accepted snapshot request, not robot link latency. */
  getGroupRequestMs(group: string): number | null { return this.#groups.get(group)?.requestMs ?? null; }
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
    if (this.#freshness !== null) this.#timers.cancel(this.#freshness);
    this.#retry = this.#freshness = null;
    this.#deadlines.clear();
    this.#limits.clear();
    this.#generation = "";
    this.#revision = 0;
    this.#store.reset();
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
      const raw = body as RegistryResponse;
      stage = "REGISTRY_GROUPS";
      const groups = groupsFrom(raw);
      stage = "REGISTRY_STORE";
      this.#store.replaceRegistry(raw.registry, raw.assignments);
      if (epoch !== this.#epoch) return;
      this.#generation = raw.preview_generation;
      this.#revision = raw.registry.registry_revision;
      for (const e of raw.registry.parameters)
        if (e.freshness_limit_ms !== null) this.#limits.set(e.id, e.freshness_limit_ms);
      for (const group of groups)
        this.#groups.set(group.id, {group, sequence: 0, requestMs: null, interval: null, timer: null, request: null, token: 0});
      // Static fixtures are fetched exactly once per successful synchronization.
      for (const p of this.#groups.values()) {
        if (p.group.mode !== "STATIC") continue;
        stage = "FIXTURE_HTTP";
        const {body, elapsed} = await this.#read("snapshot/" + p.group.id, controller);
        if (epoch !== this.#epoch) return;
        stage = "FIXTURE_STORE";
        this.#accept(p, body, elapsed);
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
      this.#accept(p, body, elapsed);
    } catch (error) {
      if (epoch !== this.#epoch || token !== p.token) return;
      if (error instanceof AccessLost) {
        this.#clear(); this.#setStatus("AUTH_REQUIRED");
      } else if (error instanceof ResyncRequired) {
        this.#clear(); void this.#sync(this.#epoch);
      } else this.#markLost(p);
    } finally {
      if (p.request === controller) p.request = null;
      if (epoch === this.#epoch && p.interval !== null)
        this.#schedule(p, token === p.token ? p.interval : 0);
    }
  }

  #accept(p: Poll, body: unknown, elapsed: number): void {
    const s = body as Snapshot;
    if (!object(s) || typeof s.preview_generation !== "string" || !s.preview_generation ||
        !positive(s.registry_revision)) throw new Error("Invalid snapshot envelope");
    if (s.preview_generation !== this.#generation || s.registry_revision !== this.#revision)
      throw new ResyncRequired();
    if (s.group !== p.group.id || !positive(s.sample_sequence) || !Array.isArray(s.records) ||
        s.records.length !== p.group.data_ids.length) throw new Error("Invalid snapshot group");
    if (s.sample_sequence <= p.sequence) return; // A cached/replayed sample never refreshes validity.
    const expected = new Set(p.group.data_ids);
    const proposed = new Map<string, number>();
    const now = this.#now();
    const records = s.records.map(r => {
      if (!object(r) || !expected.delete(r.id) ||
          r.source !== (p.group.mode === "STATIC" ? "TEST" : "LIVE"))
        throw new Error("Invalid snapshot membership");
      if (r.source !== "LIVE" || r.validity !== "VALID") return r;
      const age = r.age_ms ?? r.received_age_ms;
      if (typeof age !== "number" || !Number.isSafeInteger(age) || age < 0)
        throw new Error("Missing LIVE freshness basis");
      // Conservative receipt bound: include the entire request duration, not a
      // guessed one-way network latency. Do not invent a physical age/time.
      const deadline = now + this.#limits.get(r.id)! - age - elapsed;
      if (deadline <= now) return {...r, validity: "STALE" as const};
      proposed.set(r.id, deadline);
      return r;
    });
    const epoch = this.#epoch;
    const previousMs = p.requestMs;
    p.requestMs = elapsed;
    try { this.#store.applyBatch(records); } // Atomic validation of all record fields.
    catch (error) { p.requestMs = previousMs; throw error; }
    if (epoch !== this.#epoch) return;
    p.sequence = s.sample_sequence;
    for (const id of p.group.data_ids) this.#deadlines.delete(id);
    for (const [id, deadline] of proposed) this.#deadlines.set(id, deadline);
    this.#scheduleFreshness();
  }

  #markLost(p: Poll): void {
    const records: DataRecord[] = [];
    for (const id of p.group.data_ids) {
      this.#deadlines.delete(id);
      const r = this.#store.getData(id);
      if (r?.source === "LIVE" && r.validity !== "SIGNAL_LOST")
        records.push({...r, validity: "SIGNAL_LOST"});
    }
    const epoch = this.#epoch;
    if (records.length) this.#store.applyBatch(records);
    if (epoch === this.#epoch) this.#scheduleFreshness();
  }
  #scheduleFreshness(): void {
    if (this.#freshness !== null) this.#timers.cancel(this.#freshness);
    this.#freshness = null;
    if (!this.#deadlines.size) return;
    const epoch = this.#epoch;
    const due = Math.min(...this.#deadlines.values());
    const timer = this.#timers.schedule(() => {
      if (epoch !== this.#epoch || this.#freshness !== timer) return;
      this.#freshness = null;
      const now = this.#now(), records: DataRecord[] = [];
      for (const [id, deadline] of this.#deadlines) {
        if (deadline > now) continue;
        this.#deadlines.delete(id);
        const r = this.#store.getData(id);
        if (r?.source === "LIVE" && r.validity === "VALID") records.push({...r, validity: "STALE"});
      }
      if (records.length) this.#store.applyBatch(records);
      if (epoch === this.#epoch) this.#scheduleFreshness();
    }, Math.min(MAX_TIMER_MS, Math.max(0, Math.ceil(due - this.#now()))));
    this.#freshness = timer;
  }
}
