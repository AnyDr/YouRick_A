import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { EVENT_SEVERITY_FILTERS, eventSeverityPressed, toggleEventSeverity, eventSeverityMatches, overviewGroupHealth, DJI_BATTERY_IDS, DJI_POWER_IDS, WHEEL_RPM_IDS, WHEEL_NAMES, MOTION_ESC_ID, MOTION_POSE_ID, MOTION_STATUS_ID, MOTION_FEEDBACK_IDS, DJI_NAVIGATION_IDS, DJI_ATTITUDE_IDS, DJI_IMU_IDS, propulsionNumber, wheelPresentation, encoderPose, motionDiagnostics, MOTION_VELOCITY_IDS, propulsionText, batteryTone, djiBatteryPresentation, mainSpeedPresentation, COMPUTING_IDS, STORAGE_IDS, NETWORK_IDS, SAFETY_IDS, safetyPresentation, safetyTrayPresentation, safetyTrayMark, liveNumber, liveString, liveObject,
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
  for(const value of [-0,-0.0049,0.0049,-0.001,0.001,0,-0.0049])
    assert.deepEqual(mainSpeedPresentation({...m,value}),{value:"0.00 m/s",status:""});
  assert.deepEqual(mainSpeedPresentation({...m,value:-0.08}),{value:"-0.08 m/s",status:""});
  assert.deepEqual(mainSpeedPresentation({...m,validity:"UNAVAILABLE"}),{value:"—",status:"UNAVAILABLE"});
  assert.deepEqual(mainSpeedPresentation(null),{value:"—",status:"NO DATA"});
});

test("main HUD binds local motion input and separates speed status from numeric text",()=>{
  const main=readFileSync(new URL("../frontend/src/screens/main_hud/MainHUD.tsx",import.meta.url),"utf8").split("export function MainHUD")[1];
  assert.match(main,/const \{sessionState,control,link,motionInput,selectMotionSpeed\}=useDataRuntime\(\)/);
  assert.match(main,/mainSpeedPresentation\(motion.status==="READY"&&link.status==="CONNECTED"/);
  assert.match(main,/<strong>\{speed.value\}<\/strong>/);
  assert.match(main,/actual-speed-status/);
});

const motionRow=(id,value,producer,provenance="REPORTED")=>record(value,"VALID","LIVE",{id,producer:"motion.propulsion."+producer,provenance});
test("HUD covers all 24 DJI Registry 11 IDs and separates the four groups",()=>{
  const registry=JSON.parse(readFileSync(new URL("../../contracts/data_registry.json",import.meta.url),"utf8"));
  const ids=new Set([...DJI_POWER_IDS,...MOTION_FEEDBACK_IDS,...DJI_NAVIGATION_IDS]);
  assert.equal(ids.size,24);
  assert.deepEqual([...ids].sort(),registry.parameters.filter(e=>e.owner==="motion.propulsion").map(e=>e.id).sort());
});
test("battery metrics retain signed current and calculated power; missing provenance on unavailable is explicit",()=>{
  const [soc,voltage,current,temp,power]=DJI_POWER_IDS;
  for(const [id,value,provenance,formatted] of [[soc,69,"REPORTED","69%"],[voltage,11.684,"REPORTED","11.68 V"],
    [current,-.254,"REPORTED","-0.254 A"],[temp,22.9,"REPORTED","22.9 °C"],[power,-2.9677,"CALCULATED","-2.97 W"]]){
    const r=motionRow(id,value,"battery",provenance);
    assert.equal(propulsionText(id,r),formatted);
    assert.equal(propulsionNumber(id,{...r,provenance:provenance==="REPORTED"?"CALCULATED":"REPORTED"}),null);
    assert.equal(propulsionText(id,{...r,validity:"UNAVAILABLE",value:null,provenance:null}),"— · UNAVAILABLE");
  }
  assert.equal(propulsionText(current,motionRow(current,-.0001,"battery")),"0.000 A");
});
test("wheel direction uses normalized encoder RPM rather than raw ESC sign or other wheel",()=>{
  const raw=motionRow(MOTION_ESC_ID,Object.fromEntries(WHEEL_NAMES.map((w,i)=>[w,{rpm_raw:-100-i,angle_counts:101+i,device_stamp:123+i,state_raw:0}])),"velocity");
  for(const [i,w] of WHEEL_NAMES.entries()){
    const row=motionRow(WHEEL_RPM_IDS[i],i+15,"velocity","CALCULATED");
    assert.deepEqual(wheelPresentation(w,row,raw),{text:(i+15)+".0 RPM",direction:"FORWARD",details:{rpm:-100-i,angle:101+i,stamp:123+i,state:0}});
    assert.equal(wheelPresentation(w,{...row,value:-15},raw).direction,"REVERSE");
    assert.equal(wheelPresentation(w,{...row,value:-.004},raw).direction,"ZERO RPM");
    assert.equal(wheelPresentation(w,{...row,id:WHEEL_RPM_IDS[(i+1)%4]},raw).direction,"NO FEEDBACK");
    assert.equal(wheelPresentation(w,{...row,validity:"STALE"},{...raw,validity:"STALE"}).details,null);
  }
  assert.equal(wheelPresentation("FR",null,{...raw,value:{FR:{rpm_raw:1,angle_counts:32768,device_stamp:1,state_raw:0}}}).details,null);
  assert.equal(wheelPresentation("FR",null,{...raw,source:"TEST"}).details,null);
});
test("DJI IMU, attitude and encoder pose stay independent with explicit quality",()=>{
  for(const id of [...DJI_IMU_IDS,...DJI_ATTITUDE_IDS]){
    const r=motionRow(id,-1.23,"imu");
    assert.equal(propulsionNumber(id,r),-1.23);
    for(const bad of [{...r,validity:"SIGNAL_LOST"},{...r,source:"TEST"},{...r,producer:"motion.propulsion.velocity"},{...r,value:NaN}])
      assert.equal(propulsionNumber(id,bad),null);
  }
  const p=motionRow(MOTION_POSE_ID,{x_m:1,y_m:-2,yaw_rad:0.1},"velocity","CALCULATED");
  assert.deepEqual(encoderPose(p),{x:1,y:-2,yaw:.1});
  for(const bad of [{...p,validity:"STALE"},{...p,value:{x_m:1,yaw_rad:0}},{...p,provenance:"REPORTED"}])assert.equal(encoderPose(bad),null);
});
test("diagnostics represent observations only, never infer stop or fabricate absent counters",()=>{
  const value={phase:"FAULT",fault:"TRANSPORT",running:false,feedback_ready:false,esc_fresh:false,encoder_valid:false,stop_observed:true,transport:{tx_failures:7,invalid_crc:0,rx_read_errors:-1}};
  const r=motionRow(MOTION_STATUS_ID,value,"diagnostics");
  const d=motionDiagnostics(r);
  assert.equal(d.phase,"FAULT");assert.equal(d.fault,"TRANSPORT");assert.equal(d.stop,false);
  assert.equal(d.controlReady,false);assert.equal(d.stopDispatched,false);assert.equal(d.faultRearmReady,false);
  const recovered=motionDiagnostics({...r,value:{...value,running:true,control_ready:true,stop_dispatched:true,fault_rearm_ready:true}});
  assert.equal(recovered.feedback,false);assert.equal(recovered.stop,false);
  assert.equal(recovered.controlReady,true);assert.equal(recovered.stopDispatched,true);assert.equal(recovered.faultRearmReady,true);
  assert.equal(d.txFailures,7);assert.equal(d.crcErrors,0);assert.equal(d.rxErrors,null);assert.equal(d.expired,null);
  for(const bad of [{...r,source:"TEST"},{...r,validity:"STALE"},{...r,value:{...value,running:"false"}},{...r,value:{...value,phase:"READY"}}])
    assert.equal(motionDiagnostics(bad),null);
});
test("existing screens subscribe to LIVE groups and keep DJI local pose separate from fused state",()=>{
  const s=readFileSync(new URL("../frontend/src/screens/system_status/StatusPanels.tsx",import.meta.url),"utf8");
  const panel=name=>s.split("function "+name+"(")[1].split(/\n(?:export )?function /)[0];
  const overview=panel("OverviewPanel"), motion=panel("MotionPanel"), navigation=panel("NavigationPanel");
  const gate=/const allowed=sessionState\.workAllowed&&\(sessionState\.role==="INSPECTOR"\|\|sessionState\.role==="DEVELOPER"\);/;
  for(const view of [overview,motion]){
    assert.match(view,gate);
    assert.match(view,/useLiveGroup\(MOTION_FEEDBACK_IDS,allowed\)/);
  }
  assert.match(overview,/useLiveGroup\(DJI_NAVIGATION_IDS,allowed\)/);
  assert.match(overview,/useLiveGroup\(DJI_BATTERY_IDS,allowed\)/);
  assert.match(navigation,/useLiveGroup\(DJI_NAVIGATION_IDS,sessionState\.workAllowed&&\(sessionState\.role==="INSPECTOR"\|\|sessionState\.role==="DEVELOPER"\)\)/);
  assert.match(panel("BatteryCard"),/useLiveGroup\(DJI_POWER_IDS,battery==="dji"&&sessionState\.workAllowed&&\(sessionState\.role==="INSPECTOR"\|\|sessionState\.role==="DEVELOPER"\)\)/);
  assert.match(s,/not fused orientation or absolute heading/);
  assert.match(s,/Local encoder odometry/);
  assert.doesNotMatch(s,/TestReadout id="motion\.dji|TestReadout id="power\.battery\.dji/);
});

test("Overview health differentiates coverage, faults and link loss",()=>{
  assert.equal(overviewGroupHealth(view(record(0)),true),"OK");
  assert.equal(overviewGroupHealth(view(record(0),record(null,"UNAVAILABLE")),true),"PARTIAL");
  assert.equal(overviewGroupHealth(view(record(null,"INVALID")),true),"FAULT");
  assert.equal(overviewGroupHealth(view(record(null,"UNKNOWN")),true),"UNKNOWN");
  assert.equal(overviewGroupHealth(view(record(null,"SIGNAL_LOST")),true),"OFFLINE");
  assert.equal(overviewGroupHealth(view(record(0)),false),"OFFLINE");
});
test("Wheel zero deadband is visual only, IMU shows one decimal",()=>{
  const id=WHEEL_RPM_IDS[0];
  const r=motionRow(id,-.7,"velocity","CALCULATED");
  assert.equal(propulsionNumber(id,r),-.7);
  assert.equal(wheelPresentation("FR",r,null).text,"0.0 RPM");
  assert.equal(wheelPresentation("FR",r,null).direction,"ZERO RPM");
  for(const value of [-0.99,0.99,-0.1,0.1,-0,0,-0.99]){
    const jitter={...r,value};
    assert.equal(wheelPresentation("FR",jitter,null).text,"0.0 RPM");
    assert.equal(wheelPresentation("FR",jitter,null).direction,"ZERO RPM");
    assert.equal(propulsionNumber(id,jitter),value);
  }
  assert.equal(wheelPresentation("FR",{...r,value:-1},null).direction,"REVERSE");
  assert.equal(propulsionText(DJI_IMU_IDS[0],motionRow(DJI_IMU_IDS[0],1.234,"imu")),"1.2 m/s²");
});


test("Logger severity buttons combine independently, preserve ledger order and reset to All",()=>{
  const rows=["CRITICAL","NORMAL","WARNING","DEGRADED","CRITICAL","NOTICE","WARNING"];
  const visible=selected=>rows.filter(r=>eventSeverityMatches(selected,r));
  const pressed=selected=>EVENT_SEVERITY_FILTERS.filter(label=>eventSeverityPressed(selected,label));
  let selection=[];
  assert.deepEqual(pressed(selection),["All"]);
  assert.deepEqual(visible(selection),rows);
  for(const label of ["Critical","Warning"])selection=toggleEventSeverity(selection,label);
  assert.deepEqual(pressed(selection),["Critical","Warning"]);
  assert.deepEqual(visible(selection),["CRITICAL","WARNING","CRITICAL","WARNING"]);
  selection=toggleEventSeverity(selection,"Critical");
  assert.deepEqual(pressed(selection),["Warning"]);
  assert.deepEqual(visible(selection),["WARNING","WARNING"]);
  selection=toggleEventSeverity(selection,"Warning");
  assert.deepEqual(pressed(selection),["All"]);
  assert.deepEqual(visible(selection),rows);
  for(const label of EVENT_SEVERITY_FILTERS.slice(1))selection=toggleEventSeverity(selection,label);
  assert.deepEqual(pressed(selection),EVENT_SEVERITY_FILTERS.slice(1));
  assert.deepEqual(visible(selection),rows);
  selection=toggleEventSeverity(selection,"All");
  assert.deepEqual(pressed(selection),["All"]);
  assert.equal(eventSeverityMatches(selection,"FUTURE_LEVEL"),true);
  assert.equal(eventSeverityMatches(["Critical"],"FUTURE_LEVEL"),false);
});

test("Logger severity selection is session-local UI state; no request on toggle",()=>{
  const read=p=>readFileSync(new URL("../frontend/src/"+p,import.meta.url),"utf8");
  const main=read("app/main.tsx"), status=read("screens/system_status/SystemStatusScreen.tsx");
  const events=read("screens/system_status/EventsPanel.tsx"),css=read("styles/system-status.css");
  assert.match(main,/useState<EventSeverity\[\]>\(\[\]\)/);
  assert.match(main,/onSeverity=\{label=>setEventSeverity\(previous=>toggleEventSeverity\(previous,label\)\)\}/);
  assert.match(main,/resetStatusContext\(\) \{[\s\S]*?setEventSeverity\(\[\]\)/);
  assert.match(status,/severity=\{severity\} onSeverity=\{onSeverity\}/);
  assert.match(events,/aria-pressed=\{eventSeverityPressed\(severity,label\)\} onClick=\{\(\)=>onSeverity\(label\)\}/);
  assert.match(events,/rows\.filter\(r=>eventSeverityMatches\(severity,r\.severity\)&&/);
  assert.match(css,/\.event-filters button\[aria-pressed=true\]\{/);
});

