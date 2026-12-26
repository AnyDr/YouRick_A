import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { WebStateStore } from "../frontend/src/store/webStateStore.ts";

const registry = JSON.parse(readFileSync(new URL("../../contracts/data_registry.json", import.meta.url), "utf8"));
const fixture = JSON.parse(readFileSync(new URL("../backend/app/config/test_data.json", import.meta.url), "utf8"));
const assignments = Object.fromEntries(registry.parameters.map(entry => [
  entry.id, entry.id==="robot.program.status" ? null : Object.hasOwn(fixture.values, entry.id) ? "TEST" : "LIVE"
]));
const CPU = "system.cpu.temperature";
const BAT = "power.battery.a.soc";
const CORES = "system.cpu.cores";
const record = (id, value, source = assignments[id], extra = {}) => ({
  id, value, validity: "VALID", source,
  provenance: source === "TEST" ? "FIXTURE" : "REPORTED",
  producer: source === "TEST" ? "fixture.static" : "test.os",
  measurement_time: null, received_time: null, publication_time: null,
  age_ms: null, received_age_ms: source === "LIVE" ? 0 : null,
  ...extra
});
function ready() {
  const store = new WebStateStore();
  store.replaceRegistry(registry, assignments);
  return store;
}

test("independent store instances and stable empty snapshots", () => {
  const a = ready(), b = ready();
  assert.equal(a.getData(CPU), null);
  a.applyBatch([record(CPU, 46.5)]);
  assert.equal(b.getData(CPU), null);
  assert.equal(a.getData(CPU), a.getData(CPU));
  assert.equal(a.getRegistry(), a.getRegistry());
});

test("notify only changed Data IDs, not registry or other records", () => {
  const store = ready();
  let cpu = 0, bat = 0, reg = 0;
  store.subscribe(CPU, () => cpu++);
  store.subscribe(BAT, () => bat++);
  store.subscribeRegistry(() => reg++);
  store.applyBatch([record(CPU, 46.5), record(BAT, 82)]);
  const old = store.getData(BAT);
  store.applyBatch([record(CPU, 47), record(BAT, 82)]);
  assert.deepEqual([cpu, bat, reg], [2, 1, 0]);
  assert.equal(store.getData(BAT), old);
});

test("coherent batch visible before all notifications", () => {
  const store = ready();
  const seen = [];
  store.subscribe(CPU, () => seen.push([store.getData(CPU).value, store.getData(BAT).value]));
  store.subscribe(BAT, () => seen.push([store.getData(CPU).value, store.getData(BAT).value]));
  store.applyBatch([record(CPU, 46), record(BAT, 82)]);
  assert.deepEqual(seen, [[46, 82], [46, 82]]);
});

test("invalid late record, duplicate IDs and invalid type reject full batch", () => {
  const store = ready();
  store.applyBatch([record(CPU, 46)]);
  const old = store.getData(CPU);
  let count = 0;
  store.subscribe(CPU, () => count++);
  for (const bad of [record("system.unknown.value", 0), record(BAT, "82"), record(BAT, null), record(CPU, 48)]) {
    assert.throws(() => store.applyBatch([record(CPU, 47), bad]));
    assert.equal(store.getData(CPU), old);
    assert.equal(store.getData(BAT), null);
  }
  assert.equal(count, 0);
});

test("snapshot copies and freezes nested data and registry", () => {
  const store = ready();
  const value = { cpu0: [1, 2] };
  const entry = record(CORES, value);
  store.applyBatch([entry]);
  value.cpu0[0] = 999;
  entry.value = null;
  const snapshot = store.getData(CORES);
  assert.deepEqual(snapshot.value, { cpu0: [1, 2] });
  assert.throws(() => { snapshot.value.cpu0[0] = 3; }, TypeError);
  assert.throws(() => { snapshot.validity = "STALE"; }, TypeError);
  assert.throws(() => { store.getRegistry().registry.parameters[0].unit = "bad"; }, TypeError);
  assert.throws(() => { store.getRegistry().assignments[CPU] = "TEST"; }, TypeError);
  store.applyBatch([record(CORES, { cpu0: [1, 2] })]);
  assert.equal(store.getData(CORES), snapshot);
});

test("LIVE assignment rejects TEST even when last LIVE record is lost", () => {
  const store = ready();
  store.applyBatch([record(CPU, 46, "LIVE", {validity: "SIGNAL_LOST"})]);
  const lost = store.getData(CPU);
  assert.throws(() => store.applyBatch([record(CPU, 20, "TEST")]), /assignment mismatch/);
  assert.throws(() => store.applyBatch([record(BAT, 82, "LIVE")]), /assignment mismatch/);
  assert.equal(store.getData(CPU), lost);
  assert.equal(lost.validity, "SIGNAL_LOST");
});

test("invalid quality/source combinations are rejected", () => {
  const store = ready();
  for (const invalid of [
    record(CPU, 1, "LIVE", {validity: "UNKNOWN"}),
    record(CPU, 1, "LIVE", {provenance: "FIXTURE"}),
    record(CPU, 1, "LIVE", {provenance: null}),
    record(CPU, 1, "LIVE", {producer: null}),
    record(CPU, 1, "LIVE", {age_ms: -1}),
    record(BAT, 82, "TEST", {age_ms: 0}),
    record(BAT, 82, "TEST", {validity: "STALE"}),
    record(BAT, 82, "TEST", {measurement_time: "2026-12-21T20:00:00Z"})
  ]) assert.throws(() => store.applyBatch([invalid]));
  store.applyBatch([record(CPU, null, "LIVE", {validity: "UNKNOWN"})]);
  assert.equal(store.getData(CPU).value, null);
  store.applyBatch([record(CPU, 0)]);
  assert.equal(store.getData(CPU).value, 0);
});

test("unsubscribe releases registrations and is idempotent", () => {
  const store = new WebStateStore();
  let calls = 0;
  const listener = () => calls++;
  const off1 = store.subscribe(CPU, listener);
  const off2 = store.subscribe(CPU, listener);
  const offRegistry = store.subscribeRegistry(listener);
  assert.equal(store.getStats().subscriptions, 3);
  off1(); off1(); offRegistry();
  store.replaceRegistry(registry, assignments);
  store.applyBatch([record(CPU, 46)]);
  assert.equal(calls, 1);
  off2();
  store.applyBatch([record(CPU, 47)]);
  assert.equal(calls, 1);
  assert.equal(store.getStats().subscriptions, 0);
});

test("replace registry invalidates telemetry; preserve unchanged registry reference", () => {
  const store = ready();
  store.applyBatch([record(CPU, 46)]);
  let changes = 0, reg = 0;
  store.subscribe(CPU, () => { assert.equal(store.getData(CPU), null); changes++; });
  store.subscribeRegistry(() => reg++);
  const old = store.getRegistry();
  store.replaceRegistry(registry, assignments);
  assert.equal(store.getRegistry(), old);
  assert.deepEqual([changes, reg], [1, 0]);
  store.replaceRegistry({ ...registry, registry_revision: registry.registry_revision + 1 }, assignments);
  assert.deepEqual([changes, reg], [1, 1]);
  assert.notEqual(store.getRegistry(), old);
});

test("malformed registry, duplicates and assignment mismatch do not clear live state", () => {
  const store = ready();
  store.applyBatch([record(CPU, 46)]);
  const old = store.getData(CPU);
  const before = store.getRegistry();
  const { [CPU]: _omitted, ...missing } = assignments;
  for (const [candidate, map] of [
    [{ ...registry, schema_version: 99 }, assignments],
    [{ ...registry, parameters: [...registry.parameters, registry.parameters[0]] }, assignments],
    [registry, missing],
    [registry, { ...assignments, "system.extra.id": "LIVE" }],
    [registry, { ...assignments, [CPU]: "OTHER" }]
  ]) assert.throws(() => store.replaceRegistry(candidate, map));
  assert.equal(store.getData(CPU), old);
  assert.equal(store.getRegistry(), before);
});

test("reset purges registry and telemetry but mounted subscribers remain", () => {
  const store = ready();
  let calls = 0;
  store.subscribe(CPU, () => calls++);
  store.applyBatch([record(CPU, 46)]);
  store.reset();
  assert.equal(store.getData(CPU), null);
  assert.equal(store.getRegistry(), null);
  assert.deepEqual(store.getStats(), {registered: 0, records: 0, subscriptions: 1});
  assert.throws(() => store.applyBatch([record(CPU, 46)]));
  store.replaceRegistry(registry, assignments);
  store.applyBatch([record(CPU, 48)]);
  assert.equal(calls, 3);
});

test("bounded current cache over repeated updates; no previous records kept", () => {
  const store = ready();
  for (let i = 0; i < 500; i++) store.applyBatch([record(CPU, i), record(BAT, 82)]);
  assert.deepEqual(store.getStats(), {registered: 42, records: 2, subscriptions: 0});
  assert.equal(store.getData(CPU).value, 499);
});

test("non-JSON, cyclic and incomplete records rejected", () => {
  const store = ready();
  const cyclic = {}; cyclic.self = cyclic;
  for (const bad of [record(CORES, cyclic), record(CORES, {bad: Infinity}),
                     record(CPU, undefined), {id: CPU, value: 46}])
    assert.throws(() => store.applyBatch([bad]));
  assert.equal(store.getStats().records, 0);
});

test("one listener failure does not suppress other notifications", () => {
  const store = ready();
  let calls = 0, errors = 0;
  const original = console.error;
  console.error = () => errors++;
  try {
    store.subscribe(CPU, () => { throw new Error("test"); });
    store.subscribe(CPU, () => calls++);
    store.applyBatch([record(CPU, 46)]);
    assert.deepEqual([calls, errors], [1, 1]);
    assert.equal(store.getData(CPU).value, 46);
  } finally { console.error = original; }
});

test("invalid metadata and an unassigned source cannot create valid data", () => {
  const store = ready();
  const first = registry.parameters[0];
  for (const metadata of [
    {...first, owner: ""}, {...first, unit: 5}, {...first, update_interval_ms: null},
    {...first, freshness_limit_ms: 0}, {...first, type: "enum", enum_values: ["x", "x"]}
  ]) assert.throws(() => store.replaceRegistry({
    ...registry, parameters: [metadata, ...registry.parameters.slice(1)]
  }, assignments));
  store.replaceRegistry(registry, {...assignments, [CPU]: null});
  assert.throws(() => store.applyBatch([record(CPU, 46, "LIVE")]));
  store.applyBatch([record(CPU, null, null, {
    validity: "UNINITIALIZED", provenance: null, producer: null, received_age_ms: null
  })]);
  assert.equal(store.getData(CPU).validity, "UNINITIALIZED");
});
