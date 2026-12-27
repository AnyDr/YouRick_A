import assert from "node:assert/strict";
import test from "node:test";
import {readFileSync} from "node:fs";
import {startupIndicators, rootCapacity, piTelemetry} from "../frontend/src/screens/startup/startupStatus.ts";
const session=(patch={})=>({state:"CHECKING",confirmedAccess:false,workAllowed:false,logoutRequested:false,...patch});
const link=(status="STOPPED")=>({status});
const auth=session({state:"AUTHENTICATED",confirmedAccess:true,workAllowed:true});
const record=(value,patch={})=>({source:"LIVE",validity:"VALID",provenance:"REPORTED",value,...patch});
const storage=(patch={})=>({"system.storage.total":record(100),"system.storage.free":record(40),"system.storage.used":record(50),...patch});
const compute={"system.uptime":record(0),"system.memory.total":record(100)};
const states=(s,l,c={},d={})=>Object.fromEntries(Object.entries(startupIndicators(s,l,c,d)).map(([k,v])=>[k,v.state]));
test("initial search never infers computer or storage readiness",()=>{
  assert.deepEqual(states(session(),link()),{cpu:"unknown",radio:"checking",disk:"unknown"});
});
test("confirmed HTTPS before authentication proves Backend and link only, not protected data",()=>{
  assert.deepEqual(states(session({state:"AUTH_REQUIRED"}),link(),compute,storage()),{cpu:"confirmed",radio:"confirmed",disk:"unknown"});
});
test("connection, synchronization and unavailable WSS are distinct",()=>{
  const s=session({state:"AUTHENTICATED",confirmedAccess:true});
  for(const status of ["CONNECTING","RECONNECTING","CONNECTED"])
    assert.equal(states(s,link(status),compute,storage()).radio,"checking");
  assert.equal(states(s,link("RETRY_REQUIRED")).radio,"unavailable");
  assert.equal(states(s,link("CONNECTED"),compute,{}).disk,"unknown");
});
test("authorized synchronized context accepts real OS evidence and zero free space without claiming writable",()=>{
  const d=storage({"system.storage.free":record(0)});
  assert.deepEqual(states(auth,link("CONNECTED"),compute,d),{cpu:"confirmed",radio:"confirmed",disk:"confirmed"});
  const view=startupIndicators(auth,link("CONNECTED"),compute,d);
  assert.match(view.disk.detail,/write readiness unknown/);
  assert.match(view.cpu.detail,/core service readiness unknown/);
});
test("Storage requires all three fresh LIVE measurements and rejects invalid capacities",()=>{
  for(const r of [null,record(40,{source:"TEST"}),record(40,{provenance:"FIXTURE"}),record(null),record(-1)]){
    assert.equal(states(auth,link("CONNECTED"),compute,storage({"system.storage.free":r})).disk,"unknown");
  }
  assert.equal(states(auth,link("CONNECTED"),compute,storage({"system.storage.free":record(70)})).disk,"invalid");
});
test("source loss, invalid, stale and unavailable never confirm storage",()=>{
  for(const [validity,state] of [["SIGNAL_LOST","unavailable"],["INVALID","invalid"],["STALE","stale"],["UNAVAILABLE","unavailable"]]){
    assert.equal(states(auth,link("CONNECTED"),compute,storage({"system.storage.free":record(40,{validity})})).disk,state);
  }
});
test("logout, HTTPS loss and access denial cannot expose cached protected state",()=>{
  assert.deepEqual(states({...auth,logoutRequested:true},link("CONNECTED"),compute,storage()),{cpu:"unknown",radio:"unknown",disk:"unknown"});
  assert.deepEqual(states({...auth,state:"UNAVAILABLE",workAllowed:false},link("CONNECTED"),compute,storage()),{cpu:"unavailable",radio:"unavailable",disk:"unknown"});
  assert.equal(states({...auth,confirmedAccess:false,workAllowed:false},link("CONNECTED"),compute,storage()).disk,"unknown");
});
test("HUD-00 uses existing authorized group lifecycle, no acquisition or navigation owner",()=>{
  const s=readFileSync(new URL("../frontend/src/screens/startup/StartupScreen.tsx",import.meta.url),"utf8");
  assert.match(s,/useLiveGroup\(STARTUP_COMPUTING_IDS,visibleData\)/);
  assert.match(s,/useLiveGroup\(STORAGE_IDS,visibleData\)/);
  assert.doesNotMatch(s,/Green ✓ · Confirmed Preview function/);
  assert.doesNotMatch(s,/fetch\(|new WebSocket|setTimeout\(|setInterval\(/);
});

test("admitted initial OS snapshots can appear before synchronized work entry",()=>{
  const syncing={...auth,workAllowed:false};
  const view=startupIndicators(syncing,link("CONNECTED"),compute,storage());
  assert.equal(view.disk.state,"confirmed");
  assert.match(view.cpu.detail,/OS uptime\/RAM telemetry confirmed/);
  assert.equal(view.radio.state,"checking");
});
test("confirmed badge is green, equipment icon is informational cyan",()=>{
  const css=readFileSync(new URL("../frontend/src/styles/startup.css",import.meta.url),"utf8");
  assert.match(css,/\.subsystem\.confirmed,\.subsystem\.checking\{color:var\(--info\)\}/);
  assert.match(css,/\.subsystem\.confirmed \.subsystem-badge\{color:#4ade80/);
});

test("pre-auth disk badge uses only current public boolean, not retained authorized records",()=>{
  for(const [value,expected] of [[true,"confirmed"],[false,"unavailable"],[null,"unknown"],["true","unknown"]]){
    assert.equal(states(session({state:"AUTH_REQUIRED",storageAvailable:value}),link(),compute,storage()).disk,expected);
  }
  assert.equal(states({...auth,storageAvailable:true},link("CONNECTED"),compute,{}).disk,"unknown");
  assert.equal(states(session({state:"UNAVAILABLE",storageAvailable:true}),link()).disk,"unknown");
  assert.equal(states(session({state:"AUTH_REQUIRED",storageAvailable:true,logoutRequested:true}),link()).disk,"unknown");
});

test("filesystem segments distinguish allocated, service-available and unavailable capacity",()=>{
  assert.deepEqual(rootCapacity(storage()),{total:100,available:40,used:50,unavailable:10});
  assert.deepEqual(rootCapacity(storage({"system.storage.free":record(0),"system.storage.used":record(100)})),{total:100,available:0,used:100,unavailable:0});
  for(const patch of [
    {"system.storage.total":record(0)},
    {"system.storage.free":record(51)},
    {"system.storage.free":record(-1)},
    {"system.storage.free":record(40,{validity:"STALE"})},
    {"system.storage.used":record(50,{validity:"SIGNAL_LOST"})},
    {"system.storage.free":record(40,{source:"TEST"})},
    {"system.storage.free":record(40,{provenance:"FIXTURE"})},
    {"system.storage.free":null}
  ])assert.equal(rootCapacity(storage(patch)),null);
});

test("Pi 5 combines fresh observations without inferring readiness from HTTPS or stale records",()=>{
  assert.equal(piTelemetry(compute,storage(),true).state,"confirmed");
  assert.equal(piTelemetry({},storage(),true).state,"partial");
  assert.equal(piTelemetry(compute,storage(),false).state,"unknown");
  assert.equal(piTelemetry(compute,storage({"system.storage.free":record(40,{validity:"STALE"})}),true).state,"partial");
  assert.equal(piTelemetry(compute,storage({"system.storage.free":record(80)}),true).state,"fault");
  assert.equal(piTelemetry(compute,storage({"system.storage.free":record(0),"system.storage.used":record(100)}),true).state,"fault");
});

test("startup wheel and LiDAR are static outline pictograms using the same status markup",()=>{
  const s=readFileSync(new URL("../frontend/src/screens/startup/StartupScreen.tsx",import.meta.url),"utf8");
  assert.match(s,/motion: <><circle cx="18" cy="18" r="14.5" strokeWidth="2"\/><circle cx="18" cy="18" r="9.5"/);
  assert.match(s,/lidar: <><rect x="2.5" y="3.5" width="31" height="29" rx="4"\/><circle/);
  assert.match(s,/fill="currentColor" opacity=".2" stroke="none"/);
  assert.doesNotMatch(s,/<animate|<animateTransform/);
  assert.match(s,/\["Motion", "motion"\]/);
  assert.match(s,/\["LiDAR", "lidar"\]/);
});

test("filesystem capacity composition uses scoped, muted semantic colors",()=>{
  const css=readFileSync(new URL("../frontend/src/styles/system-status.css",import.meta.url),"utf8");
  for(const [segment,color] of [["used","#b87579"],["unavailable","#b6a16c"],["available","#65977e"]])
    assert.ok(css.includes('.storage-capacity [data-capacity="'+segment+'"]{background:'+color+'}'));
  const screen=readFileSync(new URL("../frontend/src/screens/system_status/ComputingScreen.tsx",import.meta.url),"utf8");
  assert.match(screen,/Reserved \/ unavailable/);
  assert.match(screen,/Capacity not confirmed/);
});
