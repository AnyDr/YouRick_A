import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {powerPhase} from "../frontend/src/components/dialogs/powerProgress.ts";
const read=p=>readFileSync(new URL("../frontend/src/"+p,import.meta.url),"utf8");

test("Developer hold actions select one fill surface without changing the 800 ms gate",()=>{
  const console=read("screens/developer_console/DeveloperConsole.tsx"), controls=read("components/controls/PreviewControls.tsx"), css=read("styles/working-hud.css");
  assert.match(console,/label="TAKE CONTROL".*duration=\{800\}/);
  assert.match(console,/label="RELEASE CONTROL".*duration=\{800\}/);
  assert.match(controls,/className="hold-fill"/);
  assert.doesNotMatch(controls,/hold-outline|hold-edges/);
  assert.match(controls,/holdToken.current!==token/);
  assert.match(css,/\.holding \.hold-fill\{transform:scaleX\(1\);transition:transform var\(--hold-time\) linear\}/);
  assert.doesNotMatch(css,/\.developer-control-button::after|\.take-control \.hold-outline/);
});
test("control and power notifications share presentation; existing recovery and dismissal remain",()=>{
  const power=read("components/dialogs/PowerProgressProvider.tsx"),notice=read("components/dialogs/ControlNotice.tsx"),css=read("styles/working-hud.css");
  assert.match(power,/power-progress status-panel/);
  assert.match(notice,/control-notice status-panel/);
  assert.match(notice,/reservationTime\(control.view\?\.reservation_seconds\?\?0\)/);
  assert.match(notice,/setTimeout\(\(\)=>setNotice\(""\),5000\)/);
  assert.match(power,/setTimeout\(clear,2000\)/);
  assert.match(power,/aria-modal=\{!compact\}/);
  assert.match(css,/\.power-progress-compact\{[^}]*pointer-events:none/);
  assert.match(css,/\.power-progress-compact \.power-progress\{pointer-events:auto\}/);
});
test("restart success still needs a distinct boot and synchronized authorized session",()=>{
  const observation={state:"AUTHENTICATED",workAllowed:true,connected:true,bootId:"old"};
  assert.equal(powerPhase("reboot","old","ACCEPTED",false,observation),"WAIT_REBOOT");
  assert.equal(powerPhase("reboot","old","ACCEPTED",true,observation),"UNCHANGED");
  assert.equal(powerPhase("reboot","old","ACCEPTED",false,{...observation,state:"AUTH_REQUIRED",workAllowed:false,bootId:"new"}),"AUTH_REQUIRED");
  assert.equal(powerPhase("reboot","old","ACCEPTED",false,{...observation,bootId:"new"}),"RESTORED");
  assert.equal(powerPhase("shutdown","old","ACCEPTED",false,{...observation,connected:false,workAllowed:false,bootId:null}),"SHUTDOWN_OFFLINE");
});

test("camera count requires current admitted LIVE evidence, not preview transport or fixtures",async()=>{
  const {CAMERA_STATUS_IDS,cameraAvailability}=await import("../frontend/src/screens/system_status/livePresentation.ts");
  const ready={source:"LIVE",validity:"VALID",provenance:"REPORTED",value:{state:"READY",owns_device:true,preview_state:"SIGNAL_LOST"}};
  const ids=CAMERA_STATUS_IDS,records={[ids[0]]:ready};
  assert.equal(cameraAvailability(records,ids,true).ready,1);
  assert.equal(cameraAvailability(records,ids,true).state,"PARTIAL");
  assert.equal(cameraAvailability(records,ids,false).ready,null);
  for(const quality of [{validity:"STALE"},{validity:"SIGNAL_LOST"},{source:"TEST"},{provenance:"FIXTURE"}]){
    assert.equal(cameraAvailability({[ids[0]]:{...ready,...quality}},ids,true).state,"UNKNOWN");
  }
  assert.equal(cameraAvailability(Object.fromEntries(ids.map(i=>[i,ready])),ids,true).state,"READY");
});
test("mode popup uses the original hold gate, cancels other gestures, and keeps mission actions uncommissioned",()=>{
  const main=read("screens/main_hud/MainHUD.tsx"), controls=read("components/controls/PreviewControls.tsx");
  assert.match(main,/hint="Hold to select mode" duration=\{400\}/);
  assert.match(main,/onComplete=\{\(\)=>showMode\(true\)\}/);
  assert.match(main,/if\(mode!==mission.mode&&!modeBlocked\)onChange/);
  assert.match(main,/gesturesDisabled=barBlocked\|\|modeOpen/);
  assert.match(main,/activeMission&&<HoldButton label="FINISH" duration=\{3000\} tone="finish" disabled/);
  assert.match(main,/label=\{action\} duration=\{400\} tone=\{action==="PAUSE"\?"pause":"start"\} disabled/);
  assert.match(controls,/owner.current !== e.pointerId/);
});
