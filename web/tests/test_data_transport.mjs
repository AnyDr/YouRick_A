import {webTestPython} from "./regression_python.mjs";
import {delimiter} from "node:path";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import test from "node:test";
import { WebStateStore } from "../frontend/src/store/webStateStore.ts";
import { DataSynchronization, parseRegistry, ResyncRequired } from "../frontend/src/services/dataSynchronization.ts";

// Native Node type stripping does not resolve extensionless Vite/TS imports.
// Only the transport's runtime TS dependencies are mapped in this test process.
const hooks = registerHooks({ resolve(specifier, context, next) {
  return next(["./subscriptionManager","./dataSynchronization"].includes(specifier) && context.parentURL?.endsWith("/dataTransport.ts")
    ? specifier + ".ts" : specifier, context);
}});
const {DataTransport} = await import("../frontend/src/services/dataTransport.ts");
hooks.deregister();

const registry = JSON.parse(readFileSync(new URL("../../contracts/data_registry.json", import.meta.url), "utf8"));
// Legacy REST polling transport is intentionally tested using an explicit
// historical periodic fixture. Runtime Registry 8 uses WSS for ON_CHANGE.
for(const e of registry.parameters){
  if(e.update_policy==="ON_CHANGE"&&e.id!=="robot.program.status"){
    e.update_policy="PERIODIC"; e.update_interval_ms=e.id.startsWith("system.storage.")?5000:1000;
  }
}
const fixtures = JSON.parse(readFileSync(new URL("./test_data.json", import.meta.url), "utf8")).values;
const assignments = Object.fromEntries(registry.parameters.map(e => [e.id, (e.id==="robot.program.status"||e.id.startsWith("camera.")||e.id.startsWith("storage.service.")||e.id==="vision.configuration.capture_preset") ? null : Object.hasOwn(fixtures,e.id) ? "TEST" : "LIVE"]));
const groups = [
  {id:"computing",mode:"PERIODIC",interval_ms:1000,data_ids:registry.parameters.filter(e => assignments[e.id]==="LIVE" && e.id.startsWith("system.") && !e.id.startsWith("system.storage.")).map(e=>e.id)},
  {id:"storage",mode:"PERIODIC",interval_ms:5000,data_ids:registry.parameters.filter(e=>e.id.startsWith("system.storage.")).map(e=>e.id)},
  {id:"network",mode:"PERIODIC",interval_ms:1000,data_ids:["network.interfaces","network.profile"]},
  {id:"dji_battery",mode:"PERIODIC",interval_ms:1000,data_ids:["power.battery.dji.soc", "power.battery.dji.voltage", "power.battery.dji.current", "power.battery.dji.temperature", "power.battery.dji.power"]},
  {id:"motion_velocity",mode:"PERIODIC",interval_ms:100,data_ids:["motion.velocity.x.measured", "motion.velocity.y.measured", "motion.yaw_rate.measured", "motion.wheel.fr.rpm.measured", "motion.wheel.fl.rpm.measured", "motion.wheel.rl.rpm.measured", "motion.wheel.rr.rpm.measured", "motion.wheels.esc", "motion.odometry.encoder_pose"]},
  {id:"motion_imu",mode:"PERIODIC",interval_ms:100,data_ids:["motion.dji.imu.acceleration.x", "motion.dji.imu.angular_velocity.x", "motion.dji.imu.acceleration.y", "motion.dji.imu.angular_velocity.y", "motion.dji.imu.acceleration.z", "motion.dji.imu.angular_velocity.z", "motion.dji.attitude.roll", "motion.dji.attitude.pitch", "motion.dji.attitude.yaw"]},
  {id:"motion_diagnostics",mode:"PERIODIC",interval_ms:1000,data_ids:["motion.propulsion.status"]},
  {id:"test",mode:"STATIC",interval_ms:null,data_ids:Object.keys(fixtures)}
];
const CPU = "system.cpu.temperature", TEST = Object.keys(fixtures)[0];
const response = (body,status=200) => ({status,ok:status>=200&&status<300,json:async()=>structuredClone(body)});
const envelope = (generation="gen1") => ({preview_generation:generation, registry, assignments,groups});
const record = (id, value, extra={}) => ({
  id,value,source:assignments[id],validity:value===null?"UNKNOWN":"VALID",
  provenance:assignments[id]==="TEST"?"FIXTURE":"REPORTED",
  producer:assignments[id]==="TEST"?"fixture.static":"test.os",
  measurement_time:null,received_time:null,publication_time:null,age_ms:null,
  received_age_ms:assignments[id]==="LIVE"?0:null,...extra
});
const snapshot = (group,seq=1,generation="gen1",temp=45) => ({
  preview_generation:generation,registry_revision:registry.registry_revision,group,sample_sequence:seq,
  records:groups.find(g=>g.id===group).data_ids.map(id=>record(id,group==="test"?fixtures[id]:id===CPU?temp:null))
});
const tick = () => new Promise(resolve=>setImmediate(resolve));
function deferred() {
  let resolve;
  const promise=new Promise(r=>{resolve=r;});
  return {promise,resolve};
}
function fakeTimers() {
  let now=0,id=0;
  const timers=new Map();
  return {now:()=>now,schedule(cb,delay){timers.set(++id,{cb,at:now+delay});return id;},
    cancel(i){timers.delete(i);},count:()=>timers.size,callbacks:()=>[...timers.values()].map(x=>x.cb),
    async advance(ms){
      const end=now+ms;
      for (;;) {
        const next=[...timers.entries()].sort((a,b)=>a[1].at-b[1].at)[0];
        if(!next||next[1].at>end)break;
        now=next[1].at;timers.delete(next[0]);next[1].cb();await tick();
      }
      now=end;await tick();
    }};
}
function setup() {
  const timers=fakeTimers(),store=new WebStateStore(),calls=[],statuses=[];
  const state={generation:"gen1",sequence:0,handler:null};
  const transport=new DataTransport(store,{maxConsumers:4,timers,now:timers.now,onStatus:s=>statuses.push(s),
    fetch:async(path,init)=>{
      const name=path.split("/").at(-1);calls.push({name,init});
      if(state.handler){const result=state.handler(name,init);if(result!==undefined)return result;}
      return response(name==="registry"?envelope(state.generation):snapshot(name,name==="test"?1:++state.sequence,state.generation));
    }});
  return {timers,store,calls,statuses,state,transport,async start(){transport.start();await tick();}};
}
async function ready() {const s=setup();await s.start();assert.equal(s.transport.status,"READY");return s;}
function demand(s,group="computing",rate=1000){return s.transport.acquire(group,"Screen",rate);}

test("explicit sync loads 70 IDs and static fixture only; no LIVE requests without demand",async()=>{
  const s=setup();assert.equal(s.calls.length,0);await s.start();
  assert.equal(s.transport.status,"READY");
  assert.deepEqual(s.calls.map(c=>c.name),["registry","test"]);
  assert.equal(s.store.getStats().registered,70);assert.equal(s.store.getStats().records,20);
  assert.equal(s.store.getData(TEST).source,"TEST");
  for(const {init} of s.calls)assert.deepEqual([init.method,init.cache,init.credentials],["GET","no-store","same-origin"]);
  await s.timers.advance(60000);assert.equal(s.calls.length,2);
  s.transport.stop();assert.equal(s.timers.count(),0);assert.equal(s.store.getRegistry(),null);
});

test("shared subscriptions clamp rates and release after grace",async()=>{
  const s=await ready();const a=demand(s,"computing",100),b=demand(s,"computing",200);
  await s.timers.advance(0);assert.equal(s.calls.filter(c=>c.name==="computing").length,1);
  await s.timers.advance(999);assert.equal(s.calls.length,3);
  await s.timers.advance(1);assert.equal(s.calls.length,4);
  a.release();b.release();await s.timers.advance(2999);assert.equal(s.transport.getStats().activeGroups,1);
  await s.timers.advance(1);assert.equal(s.transport.getStats().activeGroups,0);
  const count=s.calls.length;await s.timers.advance(20000);assert.equal(s.calls.length,count);
  assert.equal(s.store.getData(CPU).validity,"STALE");
  s.transport.stop();assert.equal(s.timers.count(),0);
});

test("storage and computing independent demand",async()=>{
  const s=await ready();demand(s,"storage",1);demand(s);
  await s.timers.advance(5000);
  assert.equal(s.calls.filter(c=>c.name==="computing").length,6);
  assert.equal(s.calls.filter(c=>c.name==="storage").length,2);
  assert.equal(s.calls.filter(c=>c.name==="network").length,0);
  s.transport.stop();
});

test("no overlap during slow request and rate update",async()=>{
  const s=await ready(),d=deferred();s.state.handler=n=>n==="computing"?d.promise:undefined;
  const handle=demand(s);await s.timers.advance(0);handle.update(2000);
  await s.timers.advance(2000);assert.equal(s.calls.filter(c=>c.name==="computing").length,1);
  d.resolve(response(snapshot("computing")));await tick();assert.equal(s.store.getData(CPU).value,45);
  await s.timers.advance(1999);assert.equal(s.calls.filter(c=>c.name==="computing").length,1);
  await s.timers.advance(1);assert.equal(s.calls.filter(c=>c.name==="computing").length,2);
  s.transport.stop();await tick();assert.equal(s.timers.count(),0);
});

test("duplicate or lower sequence cannot refresh state; local monotonic stale boundary",async()=>{
  const s=await ready();let seq=2;s.state.handler=n=>n==="computing"?response(snapshot(n,seq)):undefined;
  demand(s);await s.timers.advance(0);const first=s.store.getData(CPU);
  await s.timers.advance(1000);assert.equal(s.store.getData(CPU),first);
  seq=1;await s.timers.advance(1000);assert.equal(s.store.getData(CPU),first);
  await s.timers.advance(1000);assert.equal(s.store.getData(CPU).validity,"STALE");
  seq=3;await s.timers.advance(1000);assert.equal(s.store.getData(CPU).validity,"VALID");s.transport.stop();
});

test("source failure latches loss; same sequence cannot recover",async()=>{
  const s=await ready();let seq=1,failed=false;s.state.handler=n=>n==="computing"?(failed?response({},503):response(snapshot(n,seq))):undefined;
  demand(s);await s.timers.advance(0);failed=true;await s.timers.advance(1000);
  assert.deepEqual([s.store.getData(CPU).validity,s.store.getData(CPU).value],["SIGNAL_LOST",45]);
  assert.equal(s.store.getData(TEST).validity,"VALID");
  failed=false;await s.timers.advance(1000);assert.equal(s.store.getData(CPU).validity,"SIGNAL_LOST");
  seq=2;await s.timers.advance(1000);assert.equal(s.store.getData(CPU).validity,"VALID");s.transport.stop();
});

test("server receipt age plus request duration is conservative; physical age stays unknown",async()=>{
  const s=await ready(),d=deferred();s.state.handler=n=>n==="computing"?d.promise:undefined;
  demand(s);await s.timers.advance(400);const sample=snapshot("computing");
  sample.records.find(r=>r.id===CPU).received_age_ms=2700;d.resolve(response(sample));await tick();
  assert.equal(s.store.getData(CPU).validity,"STALE");assert.equal(s.store.getData(CPU).age_ms,null);s.transport.stop();
});

test("malformed group, missing/duplicate ID, TEST conflict, invalid record reject full batch",async()=>{
  const s=await ready();demand(s);await s.timers.advance(0);
  for(const mutate of [
    p=>p.group="network",p=>p.records.pop(),p=>p.records[1]=p.records[0],
    p=>p.records[0].source="TEST",p=>p.records.at(-1).value="invalid"
  ]){
    const sample=snapshot("computing",99,"gen1",99);mutate(sample);
    s.state.handler=n=>n==="computing"?response(sample):undefined;
    await s.timers.advance(1000);assert.equal(s.store.getData(CPU).value,45);assert.equal(s.store.getData(CPU).validity,"SIGNAL_LOST");
  }
  s.transport.stop();
});

test("generation mismatch resets Store, resyncs static fixture, invalidates old handles",async()=>{
  const s=await ready();const old=demand(s);await s.timers.advance(0);
  s.state.generation="gen2";await s.timers.advance(1000);
  assert.equal(s.transport.status,"READY");assert.equal(s.store.getData(CPU),null);
  assert.equal(s.calls.filter(c=>c.name==="test").length,2);assert.throws(()=>old.update(1000));
  demand(s);await s.timers.advance(0);assert.equal(s.store.getData(CPU).validity,"VALID");s.transport.stop();
});

test("401 immediately revokes whole context and aborts other group requests",async()=>{
  const s=await ready();const pending=deferred();s.state.handler=n=>n==="storage"?pending.promise:n==="computing"?response({},401):undefined;
  demand(s,"storage");demand(s);await s.timers.advance(0);
  assert.equal(s.transport.status,"AUTH_REQUIRED");assert.equal(s.store.getRegistry(),null);
  assert.equal(s.calls.find(c=>c.name==="storage").init.signal.aborted,true);
  pending.resolve(response(snapshot("storage")));await tick();assert.equal(s.store.getStats().records,0);
  await s.timers.advance(60000);assert.equal(s.calls.length,4);assert.equal(s.timers.count(),0);
});

test("timeout aborts and retries at bounded cadence, late response ignored",async()=>{
  const s=await ready(),d=deferred();s.state.handler=n=>n==="computing"?d.promise:undefined;
  demand(s);await s.timers.advance(2500);assert.equal(s.calls.at(-1).init.signal.aborted,true);
  d.resolve(response(snapshot("computing",1)));await tick();assert.equal(s.store.getData(CPU),null);
  s.state.handler=null;await s.timers.advance(1000);assert.equal(s.store.getData(CPU).validity,"VALID");s.transport.stop();
});

test("stop during initial sync or polling prevents late resurrection",async()=>{
  const s=setup(),d=deferred();s.state.handler=()=>d.promise;s.transport.start();s.transport.stop();
  d.resolve(response(envelope()));await tick();assert.equal(s.store.getRegistry(),null);assert.equal(s.timers.count(),0);
  s.state.handler=null;await s.start();const late=deferred();s.state.handler=n=>n==="computing"?late.promise:undefined;
  demand(s);await s.timers.advance(0);s.transport.stop();late.resolve(response(snapshot("computing")));await tick();
  assert.equal(s.store.getStats().records,0);assert.equal(s.timers.count(),0);
});

test("invalid registry membership fails closed and retries; no partial fixture",async(t)=>{
  const warnings=t.mock.method(console,"warn",()=>{});
  const s=setup();const bad=structuredClone(envelope());bad.groups[0].data_ids.push(TEST);
  s.state.handler=n=>n==="registry"?response(bad):undefined;
  await s.start();assert.equal(s.transport.status,"UNAVAILABLE");assert.equal(s.store.getRegistry(),null);
  s.state.handler=null;await s.timers.advance(2000);assert.equal(s.transport.status,"READY");s.transport.stop();
  assert.deepEqual(warnings.mock.calls.map(call=>call.arguments),[["Preview data synchronization failed","REGISTRY_GROUPS","Error"]]);
});

test("repeated subscribe/release cycles keep records, requests and timers bounded",async()=>{
  const s=await ready();
  for(let i=0;i<100;i++){demand(s).release();await s.timers.advance(3000);}
  assert.equal(s.store.getStats().records,32);assert.equal(s.transport.getStats().activeGroups,0);
  assert.ok(s.transport.getStats().freshnessDeadlines<=12);assert.ok(s.timers.count()<=1);
  s.transport.stop();assert.equal(s.timers.count(),0);
});

test("403 during fixture synchronization clears registry and never retries access",async()=>{
  const s=setup();s.state.handler=n=>n==="test"?response({},403):undefined;
  await s.start();assert.equal(s.transport.status,"AUTH_REQUIRED");assert.equal(s.store.getRegistry(),null);
  await s.timers.advance(60000);assert.equal(s.calls.length,2);assert.equal(s.timers.count(),0);
});

test("revision mismatch resynchronizes and invalidates demand",async()=>{
  const s=await ready();const handle=demand(s);await s.timers.advance(0);
  const mismatch=snapshot("computing",99);mismatch.registry_revision++;
  s.state.handler=n=>n==="computing"?response(mismatch):undefined;
  await s.timers.advance(1000);assert.equal(s.transport.status,"READY");assert.equal(s.store.getData(CPU),null);
  assert.throws(()=>handle.update(1000));assert.equal(s.calls.filter(c=>c.name==="registry").length,2);
  s.transport.stop();
});

test("stale scheduled poll and freshness callbacks do not create extra timers",async()=>{
  const s=await ready();const handle=demand(s);const obsolete=s.timers.callbacks()[0];
  handle.update(2000);obsolete();await tick();assert.equal(s.calls.length,2);
  await s.timers.advance(2000);assert.equal(s.calls.length,3);
  const oldCallbacks=s.timers.callbacks();await s.timers.advance(2000);
  const count=s.timers.count();for(const cb of oldCallbacks)cb();await tick();
  assert.equal(s.timers.count(),count);assert.equal(s.calls.length,4);s.transport.stop();
});

test("accepted snapshot request duration is local and reset with access",async()=>{
  const s=await ready(),d=deferred();s.state.handler=n=>n==="computing"?d.promise:undefined;
  demand(s);await s.timers.advance(250);d.resolve(response(snapshot("computing")));await tick();
  assert.equal(s.transport.getGroupRequestMs("computing"),250);
  s.transport.stop();assert.equal(s.transport.getGroupRequestMs("computing"),null);
});

test("registry and all snapshots synchronize without ES2022 Object.hasOwn",async()=>{
  const s=setup();
  const original=Object.hasOwn;
  try {
    Object.hasOwn=undefined;
    await s.start();assert.equal(s.transport.status,"READY");
    for(const g of groups.filter(g=>g.mode==="PERIODIC"))demand(s,g.id,g.interval_ms);
    await s.timers.advance(0);
    assert.equal(s.store.getStats().records,61);
    assert.equal(s.store.getData(CPU).validity,"VALID");
    // Exercise sameJson and record validation again with the same accepted values.
    await s.timers.advance(1000);
    assert.equal(s.store.getData(CPU).validity,"VALID");
    s.transport.stop();
  } finally { Object.hasOwn=original; }
});

test("sync failure stage survives retry, clears on recovery or explicit stop",async(t)=>{
  const warnings=t.mock.method(console,"warn",()=>{});
  const s=setup(),bad=structuredClone(envelope());
  bad.registry.parameters[0].owner="invalid";
  s.state.handler=n=>n==="registry"?response(bad):undefined;
  await s.start();assert.equal(s.transport.status,"UNAVAILABLE");
  assert.deepEqual(s.transport.syncFailure,{stage:"REGISTRY_STORE",kind:"Error"});
  const pending=deferred();s.state.handler=n=>n==="registry"?pending.promise:undefined;
  await s.timers.advance(2000);assert.equal(s.transport.status,"SYNCING");
  assert.deepEqual(s.transport.syncFailure,{stage:"REGISTRY_STORE",kind:"Error"});
  s.state.handler=null;pending.resolve(response(envelope()));await tick();
  assert.equal(s.transport.status,"READY");assert.equal(s.transport.syncFailure,null);
  s.transport.stop();assert.equal(s.transport.syncFailure,null);
  assert.deepEqual(warnings.mock.calls.map(call=>call.arguments),[["Preview data synchronization failed","REGISTRY_STORE","Error"]]);
});

test("fixture and envelope failures are distinguished without admitting any data",async(t)=>{
  const warnings=t.mock.method(console,"warn",()=>{});
  const s=setup();s.state.handler=n=>n==="registry"?response({}):undefined;
  await s.start();assert.deepEqual(s.transport.syncFailure,{stage:"REGISTRY_GROUPS",kind:"Error"});
  s.state.handler=n=>n==="test"?response({},503):undefined;
  await s.timers.advance(2000);
  assert.deepEqual(s.transport.syncFailure,{stage:"FIXTURE_HTTP",kind:"Error"});
  assert.equal(s.store.getStats().records,0);
  s.transport.stop();assert.equal(s.transport.syncFailure,null);
  assert.deepEqual(warnings.mock.calls.map(call=>call.arguments),[["Preview data synchronization failed","REGISTRY_GROUPS","Error"], ["Preview data synchronization failed","FIXTURE_HTTP","Error"]]);
});

test("native browser-style timer receiver restriction permits full synchronization and stop", {timeout:3000}, async()=>{
  const nativeClear=globalThis.clearTimeout;
  let enforce=true,transport,canceled=0;
  // Some browser global methods reject a foreign receiver. Import a fresh
  // module while the restriction is installed to exercise DEFAULT timers.
  globalThis.clearTimeout=function(timer){
    if(enforce&&this!==undefined&&this!==globalThis)throw new TypeError("Illegal invocation: foreign timer receiver");
    canceled++;
    return nativeClear(timer);
  };
  const loader=registerHooks({resolve(specifier,context,next){
    return next(["./subscriptionManager","./dataSynchronization"].includes(specifier)&&context.parentURL?.includes("/dataTransport.ts")
      ?specifier+".ts":specifier,context);
  }});
  try {
    const {DataTransport:BrowserTimersTransport}=await import("../frontend/src/services/dataTransport.ts?browser-timer-receiver");
    const store=new WebStateStore(),calls=[];
    transport=new BrowserTimersTransport(store,{maxConsumers:4,fetch:async path=>{
      const group=path.split("/").at(-1);calls.push(group);
      return response(group==="registry"?envelope():snapshot(group));
    }});
    transport.start();await tick();
    assert.equal(transport.status,"READY");
    for(const g of groups.filter(g=>g.mode==="PERIODIC"))transport.acquire(g.id,"Screen",g.interval_ms);
    const deadline=performance.now()+1000;
    while(store.getStats().records!==61&&performance.now()<deadline)await new Promise(r=>setTimeout(r,10));
    assert.equal(store.getStats().records,61);
    assert.deepEqual(calls.slice(0,2),["registry","test"]);
    assert.equal(store.getData(CPU).validity,"VALID");
    assert.ok(canceled>=5);
    transport.stop();
    assert.equal(transport.status,"STOPPED");assert.equal(store.getStats().records,0);
  } finally {
    // Cleanup even if the historical buggy implementation fails the assertion.
    enforce=false;
    try {transport?.stop();}
    finally {loader.deregister();globalThis.clearTimeout=nativeClear;}
  }
});

test("real loopback HTTP Backend Gateway → native fetch → Store", {timeout:15000}, async()=>{
  const {spawn}=await import("node:child_process");
  const {once}=await import("node:events");
  const {fileURLToPath}=await import("node:url");
  const backend=fileURLToPath(new URL("../backend",import.meta.url));
  const child=spawn(webTestPython(),["-B","-u","-c",`
import socket
import uvicorn
from app.main import app
from unittest.mock import patch
from sdh_fixture import FixtureSdh
patch("app.gateways.sdh_consumer.configured_consumer", side_effect=lambda *_: FixtureSdh()).start()
sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
sock.bind(("127.0.0.1", 0))
sock.listen(16)
print(sock.getsockname()[1], flush=True)
uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", log_level="error", lifespan="off")).run(sockets=[sock])
`],{env:{...process.env,PYTHONPATH:[backend,fileURLToPath(new URL(".",import.meta.url))].join(delimiter),YORIK_PREVIEW_ORIGIN:""},stdio:["ignore","pipe","pipe"]});
  let errors="",transport;
  child.stderr.on("data",chunk=>{errors=(errors+chunk).slice(-4096);});
  const exit=once(child,"exit");
  // A bounded wait avoids touching any previously deployed preview service.
  let timer;
  try {
    const port=await Promise.race([
      once(child.stdout,"data").then(([chunk])=>Number(String(chunk).trim())),
      exit.then(([code])=>{throw new Error("HTTP Backend exited: "+code+" "+errors);}),
      new Promise((_,reject)=>{timer=setTimeout(()=>reject(new Error("Backend startup timeout")),5000);})
    ]);
    assert.ok(Number.isInteger(port)&&port>0);
    const store=new WebStateStore();
    transport=new DataTransport(store,{maxConsumers:4,fetch:(path,init)=>fetch("http://127.0.0.1:"+port+path,init)});
    const waitFor=async(predicate)=>{
      const deadline=performance.now()+8000;
      while(!predicate()&&performance.now()<deadline)await new Promise(r=>setTimeout(r,25));
      assert.ok(predicate(),"HTTP transport did not synchronize: "+errors);
    };
    transport.start();await waitFor(()=>transport.status==="READY");
    for(const g of groups.filter(g=>g.id==="computing"||g.id==="storage"))transport.acquire(g.id,"Screen",g.interval_ms);
    await waitFor(()=>store.getStats().records===10);
    await waitFor(()=>store.getData("system.cpu.utilization")?.validity==="VALID");
    assert.equal(store.getData("system.storage.free").validity,"VALID");
    assert.equal(store.getData(TEST),null);
    assert.equal(store.getData("network.interfaces"),null);
  } finally {
    clearTimeout(timer);
    transport?.stop();
    child.kill("SIGTERM");
    let killTimer;
    try {await Promise.race([exit,new Promise(resolve=>{killTimer=setTimeout(()=>{child.kill("SIGKILL");resolve();},2000);})]);}
    finally {clearTimeout(killTimer);}
  }
});

// The same admission/freshness owner will receive WSS payloads in C04.03.02.
// These tests exercise that boundary directly; no socket or second Store.
function synchronizedData() {
  const timers=fakeTimers(),store=new WebStateStore();
  const data=new DataSynchronization(store,timers.now,timers);
  data.initialize(parseRegistry(envelope()));
  return {timers,store,data};
}
test("shared WSS receipt uses published age and monotonic freshness, never an invented RTT",async()=>{
  const {timers,store,data}=synchronizedData();
  const sample=snapshot("computing");
  sample.records.find(r=>r.id===CPU).received_age_ms=2700;
  assert.equal(data.accept("computing",sample,null),true);
  assert.equal(data.getGroupRequestMs("computing"),null);
  assert.equal(store.getData(CPU).age_ms,null);
  assert.equal(store.getData(CPU).received_age_ms,2700);
  await timers.advance(299);assert.equal(store.getData(CPU).validity,"VALID");
  await timers.advance(1);assert.equal(store.getData(CPU).validity,"STALE");
  assert.equal(data.accept("computing",sample,null),false);
  assert.equal(store.getData(CPU).validity,"STALE");
  assert.equal(data.accept("computing",snapshot("computing",2),null),true);
  assert.equal(store.getData(CPU).validity,"VALID");
  data.reset();assert.equal(timers.count(),0);
});
test("shared loss latch preserves sample identity and static TEST data",async()=>{
  const {timers,store,data}=synchronizedData();
  data.accept("test",snapshot("test"),null);
  data.accept("computing",snapshot("computing",2),null);
  const fixture=store.getData(TEST);
  data.markLost("computing");
  assert.equal(store.getData(CPU).validity,"SIGNAL_LOST");
  assert.equal(data.accept("computing",snapshot("computing",2),null),false);
  assert.equal(data.accept("computing",snapshot("computing",1),null),false);
  await timers.advance(10000);assert.equal(store.getData(CPU).validity,"SIGNAL_LOST");
  assert.equal(data.accept("computing",snapshot("computing",3),null),true);
  assert.equal(store.getData(CPU).validity,"VALID");
  assert.equal(store.getData(TEST),fixture);
  data.reset();
});
test("shared rejected batch retains cursor, previous duration and freshness deadline",async()=>{
  const {timers,store,data}=synchronizedData();
  data.accept("computing",snapshot("computing"),100);
  const original=store.getData(CPU);
  const malformed=snapshot("computing",2,"gen1",99);
  malformed.records.at(-1).value="invalid";
  assert.throws(()=>data.accept("computing",malformed,null));
  assert.equal(store.getData(CPU),original);
  assert.equal(data.getGroupRequestMs("computing"),100);
  await timers.advance(2899);assert.equal(store.getData(CPU).validity,"VALID");
  await timers.advance(1);assert.equal(store.getData(CPU).validity,"STALE");
  assert.equal(data.accept("computing",snapshot("computing",2),null),true);
  assert.equal(data.getGroupRequestMs("computing"),null);
  data.reset();
});
test("shared generation and revision mismatch reject without changing context",()=>{
  const {store,data,timers}=synchronizedData();
  data.accept("computing",snapshot("computing"),null);
  const old=store.getData(CPU);
  const wrongRevision=snapshot("computing",2);wrongRevision.registry_revision++;
  assert.throws(()=>data.accept("computing",wrongRevision,null),ResyncRequired);
  assert.throws(()=>data.accept("computing",snapshot("computing",2,"gen2"),null),ResyncRequired);
  assert.throws(()=>data.accept("unknown",snapshot("computing",2),null));
  assert.equal(store.getData(CPU),old);
  assert.throws(()=>data.initialize(parseRegistry(envelope("gen2"))));
  const obsolete=timers.callbacks()[0];
  data.reset();data.initialize(parseRegistry(envelope("gen2")));
  assert.equal(data.accept("computing",snapshot("computing",1,"gen2"),null),true);
  obsolete();assert.equal(timers.count(),1);
  assert.equal(store.getData(CPU).validity,"VALID");data.reset();
});
test("shared reset during Store notification cannot resurrect freshness or context",()=>{
  const {timers,store,data}=synchronizedData();
  const remove=store.subscribe(CPU,()=>{if(store.getData(CPU))data.reset();});
  assert.equal(data.accept("computing",snapshot("computing"),null),false);
  assert.equal(store.getRegistry(),null);
  assert.equal(data.freshnessDeadlines,0);assert.equal(timers.count(),0);
  assert.throws(()=>data.accept("computing",snapshot("computing"),null));
  remove();
  const removeRegistry=store.subscribeRegistry(()=>{if(store.getRegistry())data.reset();});
  data.initialize(parseRegistry(envelope()));
  assert.equal(store.getRegistry(),null);
  assert.throws(()=>data.accept("computing",snapshot("computing"),null));
  removeRegistry();
});
test("shared group metadata is isolated from later mutation and registry remains canonical",()=>{
  const timers=fakeTimers(),store=new WebStateStore(),data=new DataSynchronization(store,timers.now,timers);
  const bad=structuredClone(envelope());bad.groups[0].data_ids.push(TEST);
  assert.throws(()=>parseRegistry(bad));assert.equal(store.getRegistry(),null);
  const raw=parseRegistry(structuredClone(envelope()));
  data.initialize(raw);raw.groups[0].data_ids.length=0;
  assert.equal(data.accept("computing",snapshot("computing"),null),true);
  assert.equal(store.getStats().registered,70);
  assert.throws(()=>data.accept("computing",snapshot("computing",2),NaN));
  data.reset();
});
