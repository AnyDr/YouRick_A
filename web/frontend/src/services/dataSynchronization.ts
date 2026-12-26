// Shared Preview registry, sample admission and local freshness.
// No HTTP/WSS I/O, subscriptions, session ownership or hardware actions.
import type { TimerDriver } from "./subscriptionManager";
import type { DataRegistry, DataRecord, SourceAssignments, WebStateStore } from "../store/webStateStore";

export const MAX_TIMER_MS = 2147483647;
type Timer = ReturnType<typeof setTimeout>;
export type Group = { id: string; mode: "PERIODIC" | "STATIC" | "ON_CHANGE"; interval_ms: number | null; data_ids: string[] };
export type RegistryResponse = { preview_generation: string; registry: DataRegistry;
  assignments: SourceAssignments; groups: Group[] };
type Snapshot = { preview_generation: string; registry_revision: number; group: string;
  sample_sequence: number; records: DataRecord[] };
type GroupState = { group: Group; sequence: number; requestMs: number | null; wireRecords: DataRecord[] | null };
/** Map actual screen demand to the authorized Registry groups. A screen
 * may use IDs spanning several independent publication policies. Missing or
 * unassigned IDs do not acquire a source. No duplicate group consumers.
 */
export function liveGroupsForIds(groups: readonly Group[], ids: readonly string[]): Group[] {
  const wanted = new Set(ids);
  return groups.filter(group=>group.mode!=="STATIC" && group.data_ids.some(id=>wanted.has(id)));
}
export class ResyncRequired extends Error {}
export const positive = (n: unknown): n is number => typeof n === "number" && Number.isSafeInteger(n) && n > 0;
const object = (v: unknown): v is Record<string, unknown> => v !== null && typeof v === "object" && !Array.isArray(v);

export function parseRegistry(body: unknown): RegistryResponse {
  const raw = body as RegistryResponse;
  if (!object(raw) || typeof raw.preview_generation !== "string" || !raw.preview_generation ||
      !object(raw.registry) || !Array.isArray(raw.registry.parameters) ||
      !object(raw.assignments) || !Array.isArray(raw.groups)) throw new Error("Invalid registry envelope");
  const entries = new Map(raw.registry.parameters.map(e => [e.id, e]));
  const ids = new Set<string>(), names = new Set<string>();
  for (const g of raw.groups) {
    if (!object(g) || typeof g.id !== "string" || !/^[a-z][a-z0-9_]*$/.test(g.id) ||
        names.has(g.id) || !Array.isArray(g.data_ids) || !g.data_ids.length ||
        (g.mode !== "STATIC" && g.mode !== "PERIODIC" && g.mode !== "ON_CHANGE") ||
        (g.mode !== "PERIODIC" ? g.interval_ms !== null : !positive(g.interval_ms) || g.interval_ms > MAX_TIMER_MS))
      throw new Error("Invalid group definition");
    names.add(g.id);
    for (const id of g.data_ids) {
      const entry = entries.get(id);
      if (!entry || ids.has(id) || raw.assignments[id] !== (g.mode === "STATIC" ? "TEST" : "LIVE") ||
          (g.mode === "PERIODIC" && (entry.update_policy !== "PERIODIC" ||
            entry.update_interval_ms !== g.interval_ms || !positive(entry.freshness_limit_ms))) ||
          (g.mode === "ON_CHANGE" && (entry.update_policy !== "ON_CHANGE" ||
            entry.update_interval_ms !== null || !positive(entry.freshness_limit_ms))))
        throw new Error("Invalid group membership");
      ids.add(id);
    }
  }
  for (const id of entries.keys())
    if (raw.assignments[id] !== null && !ids.has(id)) throw new Error("Missing assigned group member");
  return raw;
}

/** One instance per active data context. Keep sample cursors through source/link
 * loss; reset only when the owning transport ends/invalidates the context.
 */
export class DataSynchronization {
  #groups = new Map<string, GroupState>();
  #generation = "";
  #revision = 0;
  #epoch = 0;
  #freshness: Timer | null = null;
  #deadlines = new Map<string, number>();
  #limits = new Map<string, number>();

  readonly #store: WebStateStore;
  readonly #now: () => number;
  readonly #timers: TimerDriver;
  constructor(store: WebStateStore, now: () => number, timers: TimerDriver) {
    this.#store = store;
    this.#now = now;
    this.#timers = timers;
  }

  /** Call after parseRegistry, on an empty/reset context. Store validates
   * complete registry metadata and owns immutable records.
   */
  initialize(raw: RegistryResponse): void {
    if (this.#groups.size || this.#generation) throw new Error("Reset data context before initialization");
    const epoch = this.#epoch;
    this.#store.replaceRegistry(raw.registry, raw.assignments);
    if (epoch !== this.#epoch) return;
    this.#generation = raw.preview_generation;
    this.#revision = raw.registry.registry_revision;
    for (const e of raw.registry.parameters)
      if (e.freshness_limit_ms !== null) this.#limits.set(e.id, e.freshness_limit_ms);
    for (const group of raw.groups)
      this.#groups.set(group.id, {group: {...group, data_ids: [...group.data_ids]}, sequence: 0, requestMs: null, wireRecords: null});
  }
  reset(): void {
    this.#epoch++;
    if (this.#freshness !== null) this.#timers.cancel(this.#freshness);
    this.#freshness = null;
    this.#deadlines.clear();
    this.#limits.clear();
    this.#groups.clear();
    this.#generation = "";
    this.#revision = 0;
    this.#store.reset();
  }
  get contextVersion(): number { return this.#epoch; }
  matchesContext(generation: string, revision: number): boolean {
    return this.#generation !== "" && generation === this.#generation && revision === this.#revision;
  }
  matchesRegistry(raw: RegistryResponse): boolean {
    if (!this.matchesContext(raw.preview_generation,raw.registry.registry_revision) ||
        !this.#store.matchesRegistry(raw.registry,raw.assignments) || raw.groups.length !== this.#groups.size) return false;
    return raw.groups.every(g => {
      const current = this.#groups.get(g.id)?.group;
      return !!current && current.mode === g.mode && current.interval_ms === g.interval_ms &&
        current.data_ids.length === g.data_ids.length && current.data_ids.every((id,i)=>id===g.data_ids[i]);
    });
  }
  getSampleSequence(group: string): number { return this.#groups.get(group)?.sequence ?? 0; }
  getGroups(): Group[] {
    return [...this.#groups.values()].map(({group}) => ({...group, data_ids: [...group.data_ids]}));
  }
  get freshnessDeadlines(): number { return this.#deadlines.size; }
  /** HTTP request duration only; null for an unsolicited WSS receipt. */
  getGroupRequestMs(group: string): number | null { return this.#groups.get(group)?.requestMs ?? null; }

  /** HTTP: elapsed covers the whole request. WSS: null means no measured
   * transit bound; use only the published age and local monotonic receipt
   * clock. In neither case invent physical age or replace source timestamps.
   * Return false for a non-new sample, including after a loss latch.
   */
  accept(group: string, body: unknown, elapsed: number | null, unchangedEvidence?: ReadonlySet<string>): boolean {
    const p = this.#groups.get(group);
    if (!p) throw new Error("Unknown snapshot group");
    if (elapsed !== null && (!Number.isFinite(elapsed) || elapsed < 0))
      throw new Error("Invalid request duration");
    const s = body as Snapshot;
    if (!object(s) || typeof s.preview_generation !== "string" || !s.preview_generation ||
        !positive(s.registry_revision)) throw new Error("Invalid snapshot envelope");
    if (s.preview_generation !== this.#generation || s.registry_revision !== this.#revision)
      throw new ResyncRequired();
    if (s.group !== p.group.id || !positive(s.sample_sequence) || !Array.isArray(s.records) ||
        s.records.length !== p.group.data_ids.length) throw new Error("Invalid snapshot group");
    const repeated = s.sample_sequence <= p.sequence;
    if (repeated && elapsed !== null) return false; // Retain existing REST duplicate behavior.
    const expected = new Set(p.group.data_ids);
    const proposed = new Map<string, number>();
    const now = this.#now();
    const records = s.records.map(r => {
      // LIVE assignment does not imply that a producer has published a sample.
      // Only a genuinely empty UNINITIALIZED LIVE record may have no source.
      const emptyLive = p.group.mode !== "STATIC" && r?.source === null &&
        r.validity === "UNINITIALIZED" && r.value === null && r.producer === null &&
        r.provenance === null && r.measurement_time === null && r.received_time === null &&
        r.age_ms === null && r.received_age_ms === null;
      if (!object(r) || !expected.delete(r.id) ||
          (!emptyLive && r.source !== (p.group.mode === "STATIC" ? "TEST" : "LIVE")))
        throw new Error("Invalid snapshot membership");
      if (unchangedEvidence?.has(r.id) && this.#store.getData(r.id)?.validity === "SIGNAL_LOST")
        return {...r, validity: "SIGNAL_LOST" as const};
      if (r.source !== "LIVE" || r.validity !== "VALID") return r;
      const age = r.age_ms ?? r.received_age_ms;
      if (typeof age !== "number" || !Number.isSafeInteger(age) || age < 0)
        throw new Error("Missing LIVE freshness basis");
      // HTTP includes the full request duration; WSS transit remains unknown.
      let deadline = now + this.#limits.get(r.id)! - age - (elapsed ?? 0);
      // A metadata-only event can carry newer evidence for just part of a
      // group. Unchanged evidence may never extend or revive a local deadline.
      if (unchangedEvidence?.has(r.id))
        deadline = Math.min(deadline, this.#deadlines.get(r.id) ?? now);
      if (deadline <= now) return {...r, validity: "STALE" as const};
      proposed.set(r.id, deadline);
      return r;
    });
    if (repeated) {
      this.#store.validateBatch(records); // WSS correlation needs validation, not a freshness update.
      return false;
    }
    const epoch = this.#epoch;
    const previousMs = p.requestMs;
    p.requestMs = elapsed;
    try { this.#store.applyBatch(records); } // Atomic validation of all record fields.
    catch (error) { p.requestMs = previousMs; throw error; }
    if (epoch !== this.#epoch) return false;
    p.sequence = s.sample_sequence;
    if (p.group.mode === "ON_CHANGE") p.wireRecords = s.records;
    for (const id of p.group.data_ids) this.#deadlines.delete(id);
    for (const [id, deadline] of proposed) this.#deadlines.set(id, deadline);
    this.#scheduleFreshness();
    return true;
  }

  acceptFreshness(group: string, body: Record<string, unknown>): boolean {
    const p = this.#groups.get(group);
    if (!p || p.group.mode !== "ON_CHANGE" || !p.wireRecords ||
        body.event !== "SOURCE_FRESHNESS" || !Array.isArray(body.records) ||
        body.records.length !== p.wireRecords.length) throw new Error("Invalid source freshness event");
    const keys = ["id","measurement_time","received_time","publication_time","age_ms","received_age_ms"];
    const metadata = new Map<string, Record<string, unknown>>();
    for (const r of body.records) {
      if (!object(r) || typeof r.id !== "string" || metadata.has(r.id) ||
          Object.keys(r).length !== keys.length || keys.some(k=>!Object.hasOwn(r,k)))
        throw new Error("Invalid freshness metadata");
      metadata.set(r.id,r);
    }
    const unchanged = new Set<string>();
    const records = p.wireRecords.map(old => {
      const current = metadata.get(old.id);
      if (!current || old.source !== "LIVE") throw new Error("Invalid producer evidence");
      if (current.received_time === old.received_time && current.measurement_time === old.measurement_time)
        unchanged.add(old.id);
      else if (typeof current.received_time !== "string" || !current.received_time)
        throw new Error("Missing producer receipt");
      return {...old,...current};
    });
    if (unchanged.size === records.length) throw new Error("No new producer evidence");
    return this.accept(group,{...body,records},null,unchanged);
  }

  markLost(group: string): void {
    const p = this.#groups.get(group);
    if (!p) return;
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
