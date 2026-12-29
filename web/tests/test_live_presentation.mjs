import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { DJI_BATTERY_IDS, MOTION_VELOCITY_IDS, propulsionText, batteryTone, djiBatteryPresentation, mainSpeedPresentation, COMPUTING_IDS, STORAGE_IDS, NETWORK_IDS, SAFETY_IDS, safetyPresentation, safetyTrayPresentation, safetyTrayMark, liveNumber, liveString, liveObject,
  quality, combinedQuality, fieldText, groupLabel, groupReceivedTime, webSessionLabel, authorityLabel, interfaces, networkProfile } from "../frontend/src/screens/system_status/livePresentation.ts";
const record=(value,validity="VALID",source="LIVE",extra={})=>({value,validity,source,received_time:null,...extra});
const view=(...records)=>({status:"READY",requestMs:0,records:Object.fromEntries(records.map((r,i)=>[i,r]))});

test("HUD mappings cover the 17 existing Core status IDs",()=>{
  const registry=JSON.parse(readFileSync(new URL("../../contracts/data_registry.json",import.meta.url),"utf8"));
  const fixture=JSON.parse(readFileSync(new URL("./test_data.json",import.meta.url),"utf8"));
  const ids=[...COMPUTING_IDS,...STORAGE_IDS,...NETWORK_IDS,...SAFETY_IDS];
  assert.equal(new Set(ids).size,17);
  assert.deepEqual(ids.slice().sort(),registry.parameters.filter(e=>["system.computing","system.safety","network.os","network.management"].includes(e.owner)&&!Object.hasOwn(fixture.values,e.id)).map(e=>e.id).sort());
});
test("zero and null differ; never read TEST as LIVE",()=>{
  assert.equal(liveNumber(record(0)),0);
  assert.equal(liveNumber(record(null,"UNKNOWN")),null);
  assert.equal(liveNumber(record(82,"VALID","TEST")),null);
  assert.equal(quality(record(82,"VALID","TEST")),"UNINITIALIZED");
  assert.equal(liveString(record("Pi 5")),"Pi 5");
  assert.equal(liveNumber(record("42")),null);
});
test("last-known values are retained explicitly; invalid data never displayed",()=>{
  for(const q of ["STALE","SIGNAL_LOST"]){
    assert.equal(liveNumber(record(42,q)),42);
    assert.equal(fieldText("42",q),"42 · "+q);
  }
  for(const q of ["UNKNOWN","UNAVAILABLE","INVALID","UNINITIALIZED"]){
    assert.equal(liveNumber(record(42,q)),null);
    assert.equal(fieldText("—",q),"— · "+q);
  }
  assert.equal(fieldText("0","VALID"),"0");
});
test("derived metric quality follows degraded source records",()=>{
  assert.equal(combinedQuality(record(100),record(0)),"VALID");
  assert.equal(combinedQuality(record(100),record(10,"STALE")),"STALE");
  assert.equal(combinedQuality(record(100,"STALE"),record(null,"INVALID")),"INVALID");
  assert.equal(combinedQuality(record(100,"SIGNAL_LOST"),record(10)),"SIGNAL_LOST");
  assert.equal(combinedQuality(record(100),null),"UNINITIALIZED");
});
test("group health does not imply sensor validity or authorize TEST",()=>{
  assert.equal(groupLabel(view(record(45))),"LIVE · OS");
  for(const missing of [null,record(null,"UNKNOWN"),record(null,"INVALID"),record(null,"UNAVAILABLE"),record(42,"VALID","TEST")])
    assert.equal(groupLabel(view(record(45),missing)),"PARTIAL · OS");
  assert.notEqual(groupLabel({...view(record(45)),status:"UNAVAILABLE"}),"LIVE · OS");
  assert.equal(groupLabel(view(record(null,"UNKNOWN"))),"UNKNOWN · OS");
  assert.equal(groupLabel(view(record(45,"STALE"))),"STALE · last sample");
  assert.equal(groupLabel(view(record(45,"SIGNAL_LOST"))),"SIGNAL_LOST · last sample");
  assert.equal(groupLabel(view(record(82,"VALID","TEST"))),"WAITING FOR DATA");
  assert.equal(groupLabel({...view(),status:"AUTH_REQUIRED"}),"AUTH REQUIRED");

});
test("received timestamp never substituted with measurement or publication",()=>{
  const r={...record(45),measurement_time:"2000-01-01",publication_time:"2026-01-01"};
  assert.equal(groupReceivedTime(view(r)),null);
  assert.equal(groupReceivedTime(view({...r,received_time:"2026-12-21T11:00:00Z"})),"2026-12-21T11:00:00Z");
});
test("network interface shape and null values preserved without simulated RSSI",()=>{
  const iface={name:"wlan0",wireless:true,state:"up",ipv4:null};
  assert.deepEqual(interfaces(record({interfaces:[iface,{name:"invalid"}]})),[iface]);
  assert.deepEqual(interfaces(record({interfaces:[iface]},"INVALID")),[]);
  assert.deepEqual(interfaces(record({interfaces:[iface]},"VALID","TEST")),[]);
  assert.deepEqual(liveObject(record({cpu0:0})),{cpu0:0});
});
test("Runtime uses one mounted provider and existing session confirmations; legacy polling removed",()=>{
  const read=p=>readFileSync(new URL("../frontend/src/"+p,import.meta.url),"utf8");
  const main=read("app/main.tsx");
  assert.match(main,/<WebStateProvider><WssDataRuntimeProvider><PowerProgressProvider><App/);
  assert.match(main,/sessionOwner.logout\(\)/);
  assert.match(main,/sessionOwner.login\(pin\)/);
  assert.match(main,/sessionOwner.checkNow\(\)/);
  assert.doesNotMatch(main,/sessionRequest|transport\.start|transport\.stop|setInterval/);
  assert.deepEqual([...main.matchAll(/fetch\("([^"]+)"/g)].map(m=>m[1]),["/api/v1/development/program/mode"]);
  for(const path of ["screens/system_status/SystemStatusScreen.tsx","screens/system_status/ComputingScreen.tsx",
    "screens/system_status/StatusPanels.tsx","screens/system_status/StatusWidgets.tsx","screens/developer_console/DeveloperConsole.tsx"])
    assert.doesNotMatch(read(path),/usePreviewSample|readComputing|readNetwork|cpuPercent|fetch\(/);
});

test("sync diagnostic remains visible during bounded retry and never claims live data",()=>{
  const failure={stage:"REGISTRY_STORE",kind:"TypeError"};
  for(const status of ["SYNCING","UNAVAILABLE"])
    assert.equal(groupLabel({...view(),status,syncFailure:failure}),"UNAVAILABLE · REGISTRY_STORE (TypeError)");
  assert.equal(groupLabel({...view(),status:"AUTH_REQUIRED",syncFailure:failure}),"AUTH REQUIRED");
});

test("network profile uses verified LIVE only and distinguishes pending/recovery",()=>{
  for(const [active,label,tone] of [["development","Development","blue"],["standalone","Standalone","green"],["office","Office","blue"]])
    assert.deepEqual(networkProfile(record({active,confirmed:active,phase:"STABLE",status_revision:"1-2-3-4-5"},"VALID","LIVE",{producer:"network.management.profile"})),{label,tone});
  assert.deepEqual(networkProfile(record({active:"standalone",confirmed:"development",phase:"PENDING",status_revision:"1-2-3-4-5"},"VALID","LIVE",{producer:"network.management.profile"})),{label:"Standalone · Pending confirmation",tone:"yellow"});
  assert.deepEqual(networkProfile(record({active:null,confirmed:"development",phase:"TRANSITION",status_revision:"1-2-3-4-5"},"VALID","LIVE",{producer:"network.management.profile"})),{label:"Transition · active unconfirmed",tone:"yellow"});
  for(const r of [record({active:"standalone",confirmed:"development",phase:"STABLE"}),record({active:"standalone",confirmed:"standalone",phase:"STABLE"},"STALE"),record({active:"standalone",confirmed:"standalone",phase:"STABLE"},"VALID","TEST")])
    assert.deepEqual(networkProfile(r),{label:"Unavailable",tone:"gray"});
});

test("session endpoint and authority evidence are independent from OS telemetry",()=>{
  assert.equal(webSessionLabel({state:"AUTHENTICATED"}),"Session endpoint reachable");
  assert.equal(webSessionLabel({state:"UNAVAILABLE"}),"Session endpoint unavailable");
  const session={role:"INSPECTOR",confirmedAccess:true,logoutRequested:false};
  const control={connected:true,view:{state:"FREE"},lost:false,failure:null};
  assert.equal(authorityLabel(session,control),"Logical authority observed");
  assert.equal(authorityLabel({...session,role:"OBSERVER"},control),"Not exposed to Observer");
  assert.equal(authorityLabel({...session,logoutRequested:true},control),"Unavailable");
  assert.equal(authorityLabel(session,{...control,view:null}),"Not confirmed");
  assert.equal(authorityLabel(session,{...control,lost:true,connected:false,failure:"AUTHORITY_UNAVAILABLE"}),"Unavailable · AUTHORITY_UNAVAILABLE");
});
test("group receipt is the oldest actual received time, not iteration order",()=>{
  assert.equal(groupReceivedTime(view(record(1,"VALID","LIVE",{received_time:"2026-12-26T14:12:52Z"}),record(2,"VALID","LIVE",{received_time:"2026-12-26T14:12:47Z"}))),"2026-12-26T14:12:47Z");
});

test("SSM projection cannot infer permission or green from fresh OS observations",()=>{
  const value={health:"UNKNOWN",coverage:"CURRENT",reason:"HARDWARE_UNQUALIFIED",physical_execution_allowed:false,sch_ack:true};
  const r=record(value,"VALID","LIVE",{producer:"system.safety.monitor"});
  assert.equal(safetyPresentation(r,true).denied,true);
  assert.equal(safetyPresentation(r,true).tone,"gray");
  for(const sample of [null,{...r,validity:"STALE"},{...r,source:"TEST"},{...r,producer:"other"},{...r,value:{...value,physical_execution_allowed:true}}]){
    assert.equal(safetyPresentation(sample,true).denied,false);
    assert.equal(safetyPresentation(sample,true).label,"UNKNOWN");
  }
  assert.equal(safetyPresentation(r,false).denied,false);
});


test("Safety tray displays a restricted/unknown-health observation without claiming a critical fault",()=>{
  const value={health:"UNKNOWN",coverage:"CURRENT",reason:"HARDWARE_UNQUALIFIED",physical_execution_allowed:false,sch_ack:true};
  const r=record(value,"VALID","LIVE",{producer:"system.safety.monitor",provenance:"CALCULATED"});
  assert.equal(safetyTrayPresentation(r,true).tone,"yellow");
  assert.equal(safetyTrayPresentation(r,true).label,"RESTRICTED");
  assert.match(safetyTrayPresentation(r,true).detail,/SSM health unknown/);
  assert.equal(safetyPresentation(r,true).tone,"gray"); // health stays UNKNOWN
  for(const reason of ["OBSERVATIONS_INCOMPLETE","SDH_UNAVAILABLE"]){
    const sample={...r,value:{...value,reason,coverage:"UNKNOWN",sch_ack:false}};
    assert.equal(safetyTrayPresentation(sample,true).tone,"yellow");
    assert.equal(safetyTrayPresentation(sample,true).label,"RESTRICTION UNCONFIRMED");
  }
  for(const sample of [null,{...r,validity:"STALE"},{...r,validity:"SIGNAL_LOST"},{...r,validity:"INVALID"},
    {...r,source:"TEST"},{...r,producer:"other"},{...r,provenance:"FIXTURE"},
    {...r,value:{...value,health:"GREEN"}},{...r,value:{...value,health:"CRITICAL"}},
    {...r,value:{...value,physical_execution_allowed:true}}]){
    assert.equal(safetyTrayPresentation(sample,true).tone,"gray");
    assert.equal(safetyTrayPresentation(sample,true).label,"UNKNOWN");
  }
  assert.equal(safetyTrayPresentation(r,false).tone,"gray");
  assert.deepEqual(["gray","yellow","red","green"].map(safetyTrayMark),["question","alert","alert","check"]);
});

test("propulsion presentation accepts only valid actual source and provenance",()=>{
  const battery=DJI_BATTERY_IDS[0], x=MOTION_VELOCITY_IDS[0];
  const b={id:battery,value:69,source:"LIVE",validity:"VALID",provenance:"REPORTED",producer:"motion.propulsion.battery"};
  const m={id:x,value:0,source:"LIVE",validity:"VALID",provenance:"CALCULATED",producer:"motion.propulsion.velocity"};
  assert.equal(propulsionText(battery,b),"69%");
  assert.equal(propulsionText(x,m),"0.00 m/s");
  assert.equal(propulsionText(x,{...m,value:-0.18},false),"-0.18");
  assert.equal(propulsionText(x,{...m,validity:"STALE"}),"— · STALE");
  assert.equal(propulsionText(battery,{...b,validity:"UNAVAILABLE",value:null}),"— · UNAVAILABLE");
  for(const r of [{...b,source:"TEST"},{...b,value:101},{...b,producer:"wrong"},null])assert.equal(propulsionText(battery,r),"—");
  assert.equal(propulsionText(x,{...m,provenance:"REPORTED"}),"—");
});

test("battery thresholds and live validity: 40 green, 20 orange, depleted red",()=>{
  for(const [soc,tone] of [[100,"green"],[40,"green"],[39.9,"orange"],[20,"orange"],[19.9,"red"],[0,"red"],[null,"gray"],[-1,"gray"],[101,"gray"],[NaN,"gray"]])
    assert.equal(batteryTone(soc),tone);
  const b={id:DJI_BATTERY_IDS[0],value:0,source:"LIVE",validity:"VALID",provenance:"REPORTED",producer:"motion.propulsion.battery"};
  assert.deepEqual(djiBatteryPresentation(b),{soc:0,tone:"red",text:"0%",charge:"0%"});
  for(const row of [null,{...b,validity:"STALE"},{...b,validity:"UNAVAILABLE"},{...b,source:"TEST"},{...b,provenance:"FIXTURE"}]){
    assert.equal(djiBatteryPresentation(row).tone,"gray");
    assert.equal(djiBatteryPresentation(row).charge,"—");
  }
});
test("main speed display removes signed zero; unavailability stays separate",()=>{
  const m={id:MOTION_VELOCITY_IDS[0],value:0,source:"LIVE",validity:"VALID",provenance:"CALCULATED",producer:"motion.propulsion.velocity"};
  for(const value of [-0,-0.004,0,0.004])
    assert.deepEqual(mainSpeedPresentation({...m,value}),{value:"0.00 m/s",status:""});
  assert.deepEqual(mainSpeedPresentation({...m,value:-0.08}),{value:"-0.08 m/s",status:""});
  assert.deepEqual(mainSpeedPresentation({...m,validity:"UNAVAILABLE"}),{value:"—",status:"UNAVAILABLE"});
  assert.deepEqual(mainSpeedPresentation(null),{value:"—",status:"NO DATA"});
});

test("main HUD binds local motion input and separates speed status from numeric text",()=>{
  const main=readFileSync(new URL("../frontend/src/screens/main_hud/MainHUD.tsx",import.meta.url),"utf8").split("export function MainHUD")[1];
  assert.match(main,/const \{sessionState,control,link,motionInput\}=useDataRuntime\(\)/);
  assert.match(main,/mainSpeedPresentation\(motion.status==="READY"&&link.status==="CONNECTED"/);
  assert.match(main,/<strong>\{speed.value\}<\/strong>/);
  assert.match(main,/actual-speed-status/);
});
