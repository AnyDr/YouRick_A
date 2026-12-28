import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { WebStateStore } from "../frontend/src/store/webStateStore.ts";
import { TEST_IDS, testNumber, testText, formatTestNumber } from "../frontend/src/components/indicators/testPresentation.ts";
const registry=JSON.parse(readFileSync(new URL("../../contracts/data_registry.json",import.meta.url),"utf8"));
const fixtures=JSON.parse(readFileSync(new URL("./test_data.json",import.meta.url),"utf8")).values;
const assignments=Object.fromEntries(registry.parameters.map(e=>[e.id,e.id==="robot.program.status"?null:Object.prototype.hasOwnProperty.call(fixtures,e.id)?"TEST":"LIVE"]));
const record=(id,value=fixtures[id],extra={})=>({id,value,validity:"VALID",source:"TEST",provenance:"FIXTURE",
  producer:"fixture.static",measurement_time:null,received_time:null,publication_time:null,age_ms:null,received_age_ms:null,...extra});

test("presentation mappings exactly cover canonical 24 TEST fixture IDs and no LIVE IDs",()=>{
  assert.equal(TEST_IDS.length,24);
  assert.deepEqual([...TEST_IDS].sort(),Object.keys(fixtures).sort());
  assert.ok(TEST_IDS.every(id=>assignments[id]==="TEST"));
});
test("all approved fixture values display explicit TEST source and preserve numeric value",()=>{
  for(const id of TEST_IDS){
    const value=fixtures[id],r=record(id);
    assert.equal(testNumber(id,r),value);
    assert.match(testText(id,r),/ · TEST$/);
    assert.notEqual(testText(id,r),"—");
  }
  assert.equal(testText("power.battery.b.current",record("power.battery.b.current")),"0.0 A · TEST");
  assert.equal(testText("navigation.attitude.roll",record("navigation.attitude.roll")),"-2.5° · TEST");
  assert.equal(testText("motion.velocity.y.measured",record("motion.velocity.y.measured")),"0.00 m/s · TEST");
  assert.equal(testText("network.wifi.rssi",record("network.wifi.rssi")),"-58 dBm · TEST");
});
test("unknown, invalid, stale, wrong source/provenance or wrong ID never display TEST numeric values",()=>{
  const id="power.battery.a.soc",good=record(id);
  for(const bad of [null,undefined,{...good,id:"power.battery.b.soc"},{...good,source:"LIVE",provenance:"MEASURED"},
    {...good,provenance:"REPORTED"},{...good,validity:"STALE"},{...good,validity:"SIGNAL_LOST"},
    {...good,validity:"INVALID"},{...good,value:null},{...good,value:"82"},{...good,value:Infinity},
    {...good,value:101},{...good,value:-1}]){
    assert.equal(testNumber(id,bad),null);
    assert.equal(testText(id,bad),"—");
  }
});
test("unitless presentation and compact label still preserve semantics",()=>{
  const id="peripherals.ptz.tilt.measured";
  assert.equal(testText(id,record(id),false),"-10 · TEST");
  assert.equal(formatTestNumber("motion.blade_station",12.5),"12.50 m");
  assert.equal(formatTestNumber("network.wifi.rssi",-58),"-58 dBm");
});
test("shared Store reset immediately removes TEST readings; LIVE values cannot substitute",()=>{
  const store=new WebStateStore();
  store.replaceRegistry(registry,assignments);
  store.applyBatch(TEST_IDS.map(id=>record(id)));
  const id="power.battery.a.soc";
  assert.equal(testText(id,store.getData(id)),"82% · TEST");
  assert.throws(()=>store.applyBatch([record(id,82,{source:"LIVE",provenance:"MEASURED"})]));
  store.reset();
  assert.equal(testText(id,store.getData(id)),"—");
  store.replaceRegistry(registry,assignments);
  assert.equal(testText(id,store.getData(id)),"—");
});
test("source wiring uses selective reads only, not polling or command paths",()=>{
  const read=p=>readFileSync(new URL("../frontend/src/"+p,import.meta.url),"utf8");
  const helper=read("components/indicators/TestReadout.tsx");
  assert.match(helper,/useData\(id\)/);
  assert.doesNotMatch(helper,/fetch\(|acquire\(|setTimeout\(|setInterval\(/);
  const tray=read("components/navigation/StatusTray.tsx"),main=read("screens/main_hud/MainHUD.tsx"),panels=read("screens/system_status/StatusPanels.tsx");
  for(const id of TEST_IDS.filter(id=>!id.startsWith("power.battery.")))
    assert.ok(panels.includes(id)||main.includes(id)||tray.includes(id),id);
  for(const battery of ["a","b","dji"])assert.ok(panels.includes('battery="'+battery+'"'));
  assert.match(panels,/power\.battery\.\$\{battery\}\.soc/);
  assert.match(tray,/Remote battery charge unknown/);
  assert.match(tray,/safetyTrayPresentation\(safety.records\[SAFETY_IDS\[0\]\]/);
  assert.match(tray,/useLiveGroup\(SAFETY_IDS,safetyAllowed\)/);
  assert.match(main,/mission\.maxSpeed/);
  assert.match(main,/mission\.startOffset/);
  assert.match(panels,/useLiveGroup\(NETWORK_IDS\)/);
});


test("Safety and Computing tray navigation and roles remain distinct",()=>{
  const read=p=>readFileSync(new URL("../frontend/src/"+p,import.meta.url),"utf8");
  const tray=read("components/navigation/StatusTray.tsx"),app=read("app/main.tsx"),status=read("screens/system_status/SystemStatusScreen.tsx"),css=read("styles/working-hud.css");
  assert.match(tray,/const safetyAllowed=sessionState.workAllowed&&\(role==="INSPECTOR"\|\|role==="DEVELOPER"\)/);
  assert.match(tray,/safetyAllowed&&link.status==="CONNECTED"&&safety.status==="READY"/);
  const observer=tray.slice(tray.indexOf('if(role==="OBSERVER")return'),tray.indexOf('  return <>',tray.indexOf('if(role==="OBSERVER")return')));
  assert.match(observer,/\{piButton\}\{cameraButton\}/);
  assert.doesNotMatch(observer,/Safety|Events|data-safety-tone/);
  assert.match(tray,/onStatus\("Computing"\).*kind="compute"\/><span>Computing<\/span>/);
  assert.match(tray,/onStatus\("Events"\).*mark=\{safetyTrayMark\(sys.tone\)\}\/><span>Safety<\/span>/);
  assert.doesNotMatch(tray,/<span>SYS<\/span>|<span>Pi 5<\/span>/);
  assert.match(app,/setActiveEvents\(tab==="Events"\)/);
  assert.match(status,/if\(next==="Events"&&fromTray\)onActiveEvents\(true\)/);
  for(const tone of ["gray","yellow","red","green"])assert.ok(css.includes(`data-safety-tone="${tone}"`));
});
