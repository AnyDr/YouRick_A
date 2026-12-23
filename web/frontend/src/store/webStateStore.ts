// Shared client cache, not a robot-state authority or transport implementation.
export type Source = "LIVE" | "TEST";
export type Validity =
  "VALID" | "STALE" | "SIGNAL_LOST" | "UNKNOWN" | "INVALID" | "UNAVAILABLE" | "UNINITIALIZED";
export type Provenance = "MEASURED" | "CALCULATED" | "REPORTED" | "CONFIRMED_APPLIED" | "FIXTURE";
export type JsonValue = null | boolean | number | string | readonly JsonValue[] |
  { readonly [key: string]: JsonValue };
type DataType = "boolean" | "integer" | "float" | "string" | "enum" | "object";
type UpdatePolicy = "PERIODIC" | "ON_CHANGE" | "ON_DELTA" | "ON_EVENT" | "DISABLED";
type Listener = () => void;

export interface RegistryEntry {
  readonly id: string;
  readonly owner: string;
  readonly type: DataType;
  readonly unit: string | null;
  readonly update_policy: UpdatePolicy;
  readonly update_interval_ms: number | null;
  readonly freshness_limit_ms: number | null;
  readonly access_policy: string;
  readonly schema_version: number;
  readonly enum_values?: readonly string[];
}
export interface DataRegistry {
  readonly schema_version: number;
  readonly registry_revision: number;
  readonly parameters: readonly RegistryEntry[];
}
export type SourceAssignments = Readonly<Record<string, Source | null>>;
export interface RegistrySnapshot {
  readonly registry: DataRegistry;
  readonly assignments: SourceAssignments;
}
export interface DataRecord {
  readonly id: string;
  readonly value: JsonValue;
  readonly validity: Validity;
  readonly source: Source | null;
  readonly provenance: Provenance | null;
  readonly producer: string | null;
  readonly measurement_time: string | null;
  readonly received_time: string | null;
  readonly publication_time: string | null;
  readonly age_ms: number | null;
  readonly received_age_ms: number | null;
}

const ID = /^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+(?![\s\S])/;
const DATA_TYPES = new Set<DataType>(["boolean", "integer", "float", "string", "enum", "object"]);
const UPDATE_POLICIES = new Set<UpdatePolicy>(["PERIODIC", "ON_CHANGE", "ON_DELTA", "ON_EVENT", "DISABLED"]);
const REGISTRY_FIELDS = [
  "id", "owner", "type", "unit", "update_policy", "update_interval_ms",
  "freshness_limit_ms", "access_policy", "schema_version"
] as const;
const VALIDITIES = new Set<Validity>([
  "VALID", "STALE", "SIGNAL_LOST", "UNKNOWN", "INVALID", "UNAVAILABLE", "UNINITIALIZED"
]);
const PROVENANCES = new Set<Provenance>([
  "MEASURED", "CALCULATED", "REPORTED", "CONFIRMED_APPLIED", "FIXTURE"
]);
const VALUE_STATES = new Set<Validity>(["VALID", "STALE", "SIGNAL_LOST"]);
const RECORD_FIELDS: readonly (keyof DataRecord)[] = [
  "id", "value", "validity", "source", "provenance", "producer", "measurement_time",
  "received_time", "publication_time", "age_ms", "received_age_ms"
];

// Own-property semantics without requiring the ES2022 Object.hasOwn runtime API.
// Do not use "in": inherited properties must still fail schema validation.
function hasOwn(value: object, key: PropertyKey): boolean {
  return Object.prototype.hasOwnProperty.call(value, key);
}

function plainObject(value: unknown): value is Record<string, unknown> {
  if (value === null || typeof value !== "object" || Array.isArray(value)) return false;
  const proto = Object.getPrototypeOf(value);
  return proto === Object.prototype || proto === null;
}

// Copy once per accepted snapshot; getSnapshot returns the cached immutable object.
function immutableJson(value: unknown, active = new Set<object>()): JsonValue {
  if (value === null || typeof value === "boolean" || typeof value === "string") return value;
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (typeof value !== "object" || value === null ||
      (!Array.isArray(value) && !plainObject(value))) throw new Error("Non-JSON snapshot value");
  if (active.has(value)) throw new Error("Cyclic snapshot value");
  active.add(value);
  try {
    if (Array.isArray(value)) return Object.freeze(Array.from(value, item => immutableJson(item, active)));
    return Object.freeze(Object.fromEntries(
      Object.entries(value).map(([key, item]) => [key, immutableJson(item, active)])
    ));
  } finally { active.delete(value); }
}

function sameJson(a: unknown, b: unknown): boolean {
  if (Object.is(a, b)) return true;
  if (Array.isArray(a) && Array.isArray(b))
    return a.length === b.length && a.every((value, i) => sameJson(value, b[i]));
  if (!plainObject(a) || !plainObject(b)) return false;
  const keys = Object.keys(a);
  return keys.length === Object.keys(b).length &&
    keys.every(key => hasOwn(b, key) && sameJson(a[key], b[key]));
}

function validInterval(value: number | null): boolean {
  return value === null || (Number.isSafeInteger(value) && value > 0);
}

function validateEntry(entry: RegistryEntry): void {
  if (!plainObject(entry) || typeof entry.id !== "string" || !ID.test(entry.id) ||
      typeof entry.owner !== "string" || !ID.test(entry.owner) ||
      !DATA_TYPES.has(entry.type) || entry.schema_version !== 1 ||
      !UPDATE_POLICIES.has(entry.update_policy) ||
      (entry.unit !== null && (typeof entry.unit !== "string" || !entry.unit.trim())) ||
      typeof entry.access_policy !== "string" || !entry.access_policy.trim() ||
      !validInterval(entry.update_interval_ms) || !validInterval(entry.freshness_limit_ms) ||
      (entry.update_policy === "PERIODIC" &&
        (entry.update_interval_ms === null || entry.freshness_limit_ms === null)))
    throw new Error("Invalid registry metadata");
  const fields = entry.type === "enum" ? [...REGISTRY_FIELDS, "enum_values"] : REGISTRY_FIELDS;
  if (Object.keys(entry).length !== fields.length || !fields.every(key => hasOwn(entry, key)))
    throw new Error("Unexpected registry metadata fields");
  if (entry.type === "enum" && (!Array.isArray(entry.enum_values) || !entry.enum_values.length ||
      !entry.enum_values.every(value => typeof value === "string" && value.trim()) ||
      new Set(entry.enum_values).size !== entry.enum_values.length))
    throw new Error("Invalid enum metadata: " + entry.id);
}

function validValue(entry: RegistryEntry, value: JsonValue): boolean {
  if (value === null) return true;
  switch (entry.type) {
    case "boolean": return typeof value === "boolean";
    case "integer": return typeof value === "number" && Number.isSafeInteger(value);
    case "float": return typeof value === "number" && Number.isFinite(value);
    case "string": return typeof value === "string";
    case "enum": return typeof value === "string" && entry.enum_values?.includes(value) === true;
    case "object": return plainObject(value);
  }
}

function validateRecord(record: DataRecord, entry: RegistryEntry, assignment: Source | null): void {
  if (Object.keys(record).length !== RECORD_FIELDS.length ||
      !RECORD_FIELDS.every(key => hasOwn(record, key))) throw new Error("Incomplete data record");
  if (!VALIDITIES.has(record.validity) || !validValue(entry, record.value))
    throw new Error("Invalid record value or validity: " + record.id);
  if (record.source !== null && record.source !== assignment)
    throw new Error("Source assignment mismatch: " + record.id);
  if (record.provenance !== null && !PROVENANCES.has(record.provenance))
    throw new Error("Unknown provenance: " + record.id);
  if (record.validity === "VALID" || record.validity === "STALE") {
    if (record.value === null) throw new Error("Missing current/last-known value: " + record.id);
  }
  if (!VALUE_STATES.has(record.validity) && record.value !== null)
    throw new Error("Unavailable record exposes a value: " + record.id);
  if (record.source === null) {
    if (record.producer !== null || record.provenance !== null ||
        record.value !== null || VALUE_STATES.has(record.validity))
      throw new Error("Unassigned source exposes data: " + record.id);
  } else if (typeof record.producer !== "string" || !record.producer.trim())
    throw new Error("Missing producer: " + record.id);
  if (record.source === "TEST") {
    if (record.provenance !== "FIXTURE" || record.validity === "STALE" ||
        record.validity === "SIGNAL_LOST" || record.measurement_time !== null || record.age_ms !== null)
      throw new Error("Invalid TEST record: " + record.id);
  } else if (record.provenance === "FIXTURE" ||
      (record.value !== null && (record.source !== "LIVE" || record.provenance === null)))
    throw new Error("Invalid LIVE provenance: " + record.id);
  if (record.source !== "LIVE" && (record.measurement_time !== null || record.age_ms !== null))
    throw new Error("Non-LIVE physical age/time: " + record.id);
  for (const time of [record.measurement_time, record.received_time, record.publication_time])
    if (time !== null && (typeof time !== "string" || !time.trim())) throw new Error("Invalid time");
  for (const age of [record.age_ms, record.received_age_ms])
    if (age !== null && (!Number.isSafeInteger(age) || age < 0)) throw new Error("Invalid age");
}

/** One instance per application. Non-telemetry domain sections are deferred. */
export class WebStateStore {
  #registry: RegistrySnapshot | null = null;
  #entries = new Map<string, RegistryEntry>();
  #telemetry = new Map<string, DataRecord>();
  #subscriptions = new Map<string, Set<Listener>>();
  #registrySubscriptions = new Set<Listener>();

  getRegistry(): RegistrySnapshot | null { return this.#registry; }
  getData(id: string): DataRecord | null { return this.#telemetry.get(id) ?? null; }

  subscribe(id: string, listener: Listener): () => void {
    // Widgets may subscribe before initial registry synchronization.
    if (typeof id !== "string" || !ID.test(id)) throw new Error("Invalid Data ID subscription");
    let group = this.#subscriptions.get(id);
    if (!group) { group = new Set(); this.#subscriptions.set(id, group); }
    const registration = () => listener();
    group.add(registration);
    return () => {
      group.delete(registration);
      if (!group.size && this.#subscriptions.get(id) === group) this.#subscriptions.delete(id);
    };
  }

  subscribeRegistry(listener: Listener): () => void {
    const registration = () => listener();
    this.#registrySubscriptions.add(registration);
    return () => { this.#registrySubscriptions.delete(registration); };
  }

  #notify(ids: Iterable<string>, registryChanged = false): void {
    const callbacks = new Set<Listener>();
    if (registryChanged) for (const listener of this.#registrySubscriptions) callbacks.add(listener);
    for (const id of ids) for (const listener of this.#subscriptions.get(id) ?? []) callbacks.add(listener);
    // A listener failure must not stop other subscriptions after an atomic update.
    for (const listener of callbacks) {
      try { listener(); } catch (error) { console.error("Web State Store listener failed", error); }
    }
  }

  replaceRegistry(registry: DataRegistry, assignments: SourceAssignments): void {
    if (!plainObject(registry) || registry.schema_version !== 1 ||
        !Number.isSafeInteger(registry.registry_revision) || registry.registry_revision < 1 ||
        !Array.isArray(registry.parameters) || !plainObject(assignments))
      throw new Error("Invalid registry synchronization");
    const snapshot = immutableJson({ registry, assignments }) as unknown as RegistrySnapshot;
    const entries = new Map<string, RegistryEntry>();
    for (const entry of snapshot.registry.parameters) {
      validateEntry(entry);
      if (entries.has(entry.id) || !hasOwn(snapshot.assignments, entry.id))
        throw new Error("Duplicate registry ID or missing assignment");
      const source = snapshot.assignments[entry.id];
      if (source !== null && source !== "LIVE" && source !== "TEST")
        throw new Error("Invalid source assignment: " + entry.id);
      entries.set(entry.id, entry);
    }
    if (Object.keys(snapshot.assignments).length !== entries.size)
      throw new Error("Assignments must cover exactly the permitted registry IDs");
    // A full synchronization explicitly invalidates cached telemetry, even if the
    // metadata is unchanged. Transport/generation admission belongs to the gateway.
    const changed = [...this.#telemetry.keys()];
    const registryChanged = !sameJson(snapshot, this.#registry);
    if (registryChanged) this.#registry = snapshot;
    this.#entries = entries;
    this.#telemetry.clear();
    this.#notify(changed, registryChanged);
  }

  matchesRegistry(registry: DataRegistry, assignments: SourceAssignments): boolean {
    return sameJson(this.#registry, {registry, assignments});
  }
  // Validate a repeated WSS snapshot without touching values or listeners.
  validateBatch(records: readonly DataRecord[]): void { this.#stageBatch(records); }
  #stageBatch(records: readonly DataRecord[]): Map<string, DataRecord> {
    if (!this.#registry || !Array.isArray(records) || records.length > this.#entries.size)
      throw new Error("Registry not synchronized or invalid batch");
    const staged = new Map<string, DataRecord>();
    for (const raw of records) {
      if (!plainObject(raw) || typeof raw.id !== "string" || staged.has(raw.id))
        throw new Error("Invalid or duplicate record ID in batch");
      const entry = this.#entries.get(raw.id);
      if (!entry) throw new Error("Unregistered Data ID: " + raw.id);
      const record = immutableJson(raw) as unknown as DataRecord;
      validateRecord(record, entry, this.#registry.assignments[raw.id]);
      staged.set(raw.id, record);
    }
    return staged;
  }
  applyBatch(records: readonly DataRecord[]): void {
    const staged = this.#stageBatch(records);
    // Validate the entire batch before making any change. Never keep prior samples.
    const changed: string[] = [];
    for (const [id, record] of staged) {
      if (!sameJson(record, this.#telemetry.get(id))) {
        this.#telemetry.set(id, record);
        changed.push(id);
      }
    }
    this.#notify(changed);
  }

  reset(): void {
    const changed = [...this.#telemetry.keys()];
    const registryChanged = this.#registry !== null;
    this.#registry = null;
    this.#entries.clear();
    this.#telemetry.clear();
    // Mounted widgets remain subscribed and can observe a future synchronization.
    this.#notify(changed, registryChanged);
  }

  getStats(): Readonly<{ registered: number; records: number; subscriptions: number }> {
    let subscriptions = this.#registrySubscriptions.size;
    for (const group of this.#subscriptions.values()) subscriptions += group.size;
    return { registered: this.#entries.size, records: this.#telemetry.size, subscriptions };
  }
}
