import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { SubscriptionManager, RELEASE_GRACE_MS } from "../frontend/src/services/subscriptionManager.ts";

function fakeTimers() {
  let now = 0, id = 0;
  const timers = new Map();
  return {
    schedule(callback, delay) {
      timers.set(++id, {callback, at: now + delay});
      return id;
    },
    cancel(timer) { timers.delete(timer); },
    advance(ms) {
      const end = now + ms;
      while (true) {
        const next = [...timers.entries()].sort((a,b) => a[1].at - b[1].at)[0];
        if (!next || next[1].at > end) break;
        now = next[1].at;
        timers.delete(next[0]);
        next[1].callback();
      }
      now = end;
    },
    count: () => timers.size,
    callbacks: () => [...timers.values()].map(x => x.callback)
  };
}
const defaults = [
  {id: "computing", minIntervalMs: 1000, maxConsumers: 4},
  {id: "motion", minIntervalMs: 100, maxConsumers: 4}
];
function setup(groups = defaults) {
  const timers = fakeTimers(), events = [];
  const manager = new SubscriptionManager(groups, change => events.push(change), timers);
  return { manager, timers, events };
}

test("one transport demand per group and four consumer classes", () => {
  const {manager, events} = setup();
  for (const category of ["Core", "Operational", "Screen", "Extended"])
    manager.acquire("computing", category, 1000);
  assert.deepEqual(events, [{type:"subscribe", group:"computing", intervalMs:1000}]);
  assert.deepEqual(manager.getStats(), {
    configuredGroups:2, activeGroups:1, consumers:4, releaseTimers:0,
    byClass:{Core:1, Operational:1, Screen:1, Extended:1}
  });
});

test("fastest permitted interval, rate changes and remaining consumers", () => {
  const {manager, events} = setup();
  const slow = manager.acquire("motion", "Screen", 1000);
  const fast = manager.acquire("motion", "Operational", 200);
  fast.update(50);
  fast.update(80);  // Both clamped to 100 ms; no redundant update.
  fast.release();
  slow.update(500);
  assert.deepEqual(events.map(x => [x.type,x.intervalMs]), [
    ["subscribe",1000],["update",200],["update",100],["update",1000],["update",500]
  ]);
  assert.deepEqual(manager.getPlan(), [{group:"motion", intervalMs:500}]);
});

test("last consumer release waits exactly 3000 ms", () => {
  const {manager, timers, events} = setup();
  manager.acquire("computing","Screen",1000).release();
  assert.equal(timers.count(), 1);
  timers.advance(RELEASE_GRACE_MS-1);
  assert.equal(manager.getStats().activeGroups, 1);
  assert.equal(events.length, 1);
  timers.advance(1);
  assert.equal(manager.getStats().activeGroups, 0);
  assert.equal(timers.count(), 0);
  assert.deepEqual(events.at(-1), {type:"unsubscribe",group:"computing"});
});

test("reacquire during grace cancels timer without duplicate subscribe", () => {
  const {manager,timers,events} = setup();
  manager.acquire("computing","Screen",1000).release();
  const oldCallback = timers.callbacks()[0];
  timers.advance(2999);
  const handle = manager.acquire("computing","Extended",1000);
  oldCallback(); // Simulate cancellation race.
  timers.advance(5000);
  assert.equal(timers.count(), 0);
  assert.equal(events.length, 1);
  assert.equal(manager.getStats().activeGroups, 1);
  handle.release();
  timers.advance(3000);
  assert.equal(events.length, 2);
});

test("reacquire at another rate emits update, not resubscribe", () => {
  const {manager,events,timers} = setup();
  manager.acquire("motion","Screen",200).release();
  timers.advance(1000);
  manager.acquire("motion","Screen",500);
  assert.deepEqual(events.map(x => [x.type,x.intervalMs]), [["subscribe",200],["update",500]]);
  assert.equal(timers.count(), 0);
});

test("authority revoke immediately removes demand, timer and old handles", () => {
  const {manager,timers,events} = setup();
  const h = manager.acquire("motion","Operational",100);
  h.release();
  const oldCallback = timers.callbacks()[0];
  const other = manager.acquire("computing","Core",1000);
  manager.revoke("motion");
  oldCallback();
  timers.advance(3000);
  assert.equal(timers.count(), 0);
  assert.deepEqual(events.filter(x=>x.type==="unsubscribe"), [{type:"unsubscribe",group:"motion"}]);
  assert.throws(() => h.update(200), /Inactive/);
  assert.throws(() => manager.acquire("motion","Operational",100));
  assert.deepEqual(manager.getPlan(), [{group:"computing",intervalMs:1000}]);
  other.release();
});

test("session reset is immediate, idempotent and invalidates pending callbacks", () => {
  const {manager,timers,events} = setup();
  const live = manager.acquire("computing","Core",1000);
  manager.acquire("motion","Operational",100).release();
  const stale = timers.callbacks()[0];
  manager.reset();
  manager.reset();
  stale();
  live.release();
  timers.advance(5000);
  assert.equal(events.filter(x=>x.type==="unsubscribe").length, 2);
  assert.equal(timers.count(), 0);
  assert.equal(manager.getStats().configuredGroups,0);
  assert.equal(manager.getStats().consumers,0);
  assert.throws(() => live.update(100));
  assert.throws(() => manager.acquire("computing","Core",1000));
});

test("consumer limits and malformed requests leave current plan intact", () => {
  const {manager,events} = setup([{id:"computing",minIntervalMs:1000,maxConsumers:1}]);
  const handle = manager.acquire("computing","Core",100);
  for (const args of [
    ["computing","Screen",1000],["unknown","Core",1000],
    ["computing","bad",1000],["computing","Core",0],
    ["computing","Core",NaN],["computing","Core",1.5]
  ]) assert.throws(() => manager.acquire(...args));
  assert.throws(() => handle.update(Infinity));
  assert.deepEqual(events,[{type:"subscribe",group:"computing",intervalMs:1000}]);
  assert.equal(manager.getStats().consumers,1);
});

test("invalid or duplicate group definitions rejected", () => {
  for (const groups of [
    [defaults[0],defaults[0]], [{...defaults[0],id:" "}],
    [{...defaults[0],minIntervalMs:0}], [{...defaults[0],maxConsumers:0}],
    [{...defaults[0],maxConsumers:1.5}]
  ]) assert.throws(() => setup(groups));
});

test("repeated subscribe/release has at most one timer and no accumulated history", () => {
  const {manager,timers,events} = setup();
  for (let i=0;i<500;i++) {
    const handle = manager.acquire("motion","Screen",100);
    handle.release();
    handle.release();
    assert.equal(timers.count(),1);
    assert.equal(manager.getStats().consumers,0);
  }
  assert.equal(events.length,1);
  timers.advance(3000);
  assert.equal(timers.count(),0);
  assert.equal(manager.getStats().activeGroups,0);
  assert.equal(events.length,2);
});

test("separate groups use independent rates and timers", () => {
  const {manager,timers,events} = setup();
  const a=manager.acquire("computing","Core",100);
  const b=manager.acquire("motion","Screen",100);
  a.release(); timers.advance(1000); b.release();
  assert.equal(timers.count(),2);
  timers.advance(2000);
  assert.deepEqual(manager.getPlan(),[{group:"motion",intervalMs:100}]);
  timers.advance(1000);
  assert.equal(manager.getStats().activeGroups,0);
  assert.deepEqual(events.filter(x=>x.type==="unsubscribe").map(x=>x.group),["computing","motion"]);
});

test("callback failure leaves inspectable demand and releases cleanly", () => {
  const timers=fakeTimers();
  const original=console.error;
  let errors=0;
  console.error=()=>errors++;
  try {
    const manager=new SubscriptionManager(defaults,()=>{throw new Error("test");},timers);
    const handle=manager.acquire("computing","Core",1000);
    assert.deepEqual(manager.getPlan(),[{group:"computing",intervalMs:1000}]);
    handle.release();
    timers.advance(3000);
    assert.deepEqual(manager.getPlan(),[]);
    assert.equal(manager.getStats().consumers,0);
    assert.equal(errors,2);
  } finally {console.error=original;}
});

test("registry uses approved visual rates and provisional 3:1 freshness", () => {
  const registry = JSON.parse(readFileSync(new URL("../../contracts/data_registry.json", import.meta.url), "utf8"));
  const entries = new Map(registry.parameters.map(e=>[e.id,e]));
  assert.equal(registry.registry_revision,11);
  assert.equal(entries.size,70);
  for (const [interval, ids] of [
    [100,["motion.velocity.x.measured","motion.velocity.y.measured","motion.yaw_rate.measured",
      "navigation.attitude.roll","navigation.attitude.pitch","navigation.attitude.yaw",
      "peripherals.ptz.pan.measured","peripherals.ptz.tilt.measured"]],
    [200,["motion.blade_station","power.battery.a.current","power.battery.b.current",
      "navigation.clearance.front","navigation.clearance.rear","navigation.clearance.left","navigation.clearance.right"]],
    [500,["power.battery.a.voltage","power.battery.b.voltage","network.wifi.rssi"]],
    [1000,["system.cpu.temperature","system.cpu.utilization","system.memory.available",
      "power.battery.a.soc","power.battery.a.temperature"]],
    [5000,["system.storage.free","system.storage.used","storage.service.capacity"]]
  ]) for (const id of ids) {
    assert.equal(entries.get(id).update_interval_ms,interval,id);
    assert.equal(entries.get(id).freshness_limit_ms,interval*3,id);
  }
  const events=new Map([
    ["system.safety.status",3000],["system.identity.model",3000],["system.memory.total",3000],
    ["system.memory.swap.total",3000],["system.storage.total",15000],
    ["network.interfaces",3000],["network.profile",3000],["robot.program.status",3000],
    ...Array.from({length:5},(_,i)=>[`camera.cam0${i+1}.status`,3000]),["storage.service.status",3000],["vision.configuration.capture_preset",3000]
  ]);
  assert.deepEqual(new Set(registry.parameters.filter(e=>e.update_policy==="ON_CHANGE").map(e=>e.id)),new Set(events.keys()));
  for(const [id,freshness] of events){
    assert.equal(entries.get(id).update_interval_ms,null,id);
    assert.equal(entries.get(id).freshness_limit_ms,freshness,id);
  }
});
