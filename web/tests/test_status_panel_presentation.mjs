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
test("Max Speed uses SCH readback; Start Offset remains a TEST draft",()=>{
  const main=read("screens/main_hud/MainHUD.tsx"),app=read("app/main.tsx"),popup=read("screens/main_hud/ParameterPopup.tsx");
  assert.match(main,/disabled=\{!speedAllowed\|\|gesturesDisabled\}/);
  assert.match(main,/control.view\?\.motion_speed/);
  assert.match(main,/selectMotionSpeed\(value,speedProfile.revision\)/);
  assert.doesNotMatch(main,/mission\.maxSpeed/);
  assert.match(popup,/speedProfile\?\.options_percent/);
  assert.match(main,/disabled=\{!parameterAllowed\|\|mission.program!=="IDLE"\|\|gesturesDisabled\}/);
  assert.match(main,/onParameter\(parameter,value\)/);
  assert.match(main,/mission.startOffset/);
  const draftHandler=app.slice(app.indexOf("function editTestParameter("),app.indexOf("useEffect(()=>",app.indexOf("function editTestParameter(")));
  assert.match(draftHandler,/!workAllowed\|\|!controlAllowed\|\|!operatorView\|\|!program/);
  assert.match(draftHandler,/!validDraftParameter\(parameter,value\)/);
  assert.match(draftHandler,/setParameterDraft\(prev=>/);
  assert.doesNotMatch(draftHandler,/fetch\(|setMission\(|requestPower\(/);
  assert.match(app,/setModeRequest\(null\);setParameterDraft\(emptyParameterDraft\)/);
  assert.match(popup,/TEST · LOCAL ONLY/);
  assert.doesNotMatch(popup,/wheel_ceiling_rpm/);
  assert.doesNotMatch(main,/"Selected"/);
  for(const label of ["Pending","Unconfirmed","Rejected"])assert.ok(main.includes('"'+label+'"'));
});
test("main layout presents status after actions and shares Vision palette without altering its values",()=>{
  const main=read("screens/main_hud/MainHUD.tsx"),css=read("styles/working-hud.css"),startup=read("styles/startup.css"),vision=read("styles/system-status.css");
  assert.ok(main.indexOf('label={action}')<main.indexOf('className={"program-state'));
  assert.match(css,/\.main-hud \.program-state\{[^}]*background:transparent/);
  assert.match(css,/\.motion-anchor,\.ptz-anchor\{top:min\(73%,calc\(100% - 112px\)\)\}/);
  assert.match(css,/\.inspection-identity-dialog\.dialog\{width:max-content;/);
  assert.match(startup,/--selection-active:#263f5e;--selection-accent:#60a5fa;--selection-text:#dbeafe/);
  assert.match(vision,/\.vision-camera-cell \.vision-check\[aria-pressed=true\]\{border-color:var\(--selection-accent\);background:var\(--selection-active\);color:var\(--selection-text\)\}/);
  assert.match(css,/\.light-zone\.selected-zone\{border:1px solid var\(--selection-accent\);background:var\(--selection-active\)/);
});

test("Main HUD respects applied crosshair preference and keeps ordinary status transparent",()=>{
  const main=read("screens/main_hud/MainHUD.tsx"), app=read("app/main.tsx"), css=read("styles/working-hud.css");
  assert.match(app, /<MainHUD showReticle=\{settings.values.system.crosshair\}/);
  assert.match(main, /<CoursePlaceholder reticle=\{showReticle\}/);
  assert.match(main, /<CoursePlaceholder reticle=\{false\}/);
  assert.match(main, /reticle&&<svg className="test-reticle"/);
  assert.match(main, /!compact&&\(mission.requestStatus\|\|!mission.program\)/);
  assert.match(css, /\.main-hud \.mission-bar\{[^}]*background:transparent/);
  assert.match(main, /className="mode-chevron"/);
});

test("Setup has one chamber row with stable IDs and maintains blade identity guard",()=>{
  const setup=read("screens/inspection_setup/InspectionSetup.tsx"), css=read("styles/inspection-setup.css");
  assert.match(setup, /CH1:"LE",CH2:"BWC2",CH3:"BWC3",CH4:"TE"/);
  assert.match(setup, /draft.blade!==blade&&draft.serial.trim\(\)/);
  assert.match(setup, /select\(blade,null\)/);
  assert.doesNotMatch(setup, /label:"Turbine Name"|Pi clock not verified|className="chamber-row"/);
  assert.match(setup, /className="setup-date"[\s\S]*?Date[\s\S]*?Operator[\s\S]*?className="setup-columns"/);
  assert.match(css, /\.setup-columns\{[^}]*align-items:stretch/);
});


test("Setup removes redundant captions without disguising unknown data or changing selection",()=>{
  const setup=read("screens/inspection_setup/InspectionSetup.tsx"),css=read("styles/inspection-setup.css");
  assert.doesNotMatch(setup,/setup-heading|TEST · LOCAL DRAFT|catalogue not connected|storage not connected|<span>Blade position<\/span>/);
  assert.match(setup,/className="setup-panel setup-field"><span>Date/);
  assert.match(setup,/className="setup-panel setup-field"><span>Operator/);
  assert.match(setup,/className="setup-blade-select" aria-label="Blade position"/);
  assert.match(setup,/progress unknown/);
  assert.match(setup,/<strong>—\/\{p.required\}<\/strong>/);
  assert.match(setup,/No inspection will be registered/);
  assert.match(css,/\.setup-date \.setup-field\{grid-template-columns:max-content minmax\(0,1fr\)/);
  assert.match(read("styles/startup.css"),/\.startup-footer \.startup-login\{[^}]*background:#0b121b/);
});

test("Setup date and operator fields fit their cards with consistent headings",()=>{
  const setup=read("screens/inspection_setup/InspectionSetup.tsx"),css=read("styles/inspection-setup.css");
  assert.match(setup,/<h2>Turbine <small>/);
  assert.match(setup,/<h2>Blade configuration <b/);
  assert.match(css,/\.setup-panel h2,\.setup-date \.setup-field>span\{font-size:16px;font-weight:700/);
  assert.match(css,/\.setup-date input\[type=date\]\{[^}]*width:min\(100%,170px\)/);
  assert.match(css,/\.setup-date input\{[^}]*min-width:0;max-width:100%;justify-self:end/);
  assert.match(css,/\.setup-date input:not\(\[type=date\]\)\{width:90%/);
});

test("Setup footer remains mounted on field focus, and date is centered without changing native picker",()=>{
  const setup=read("screens/inspection_setup/InspectionSetup.tsx"),css=read("styles/inspection-setup.css");
  assert.doesNotMatch(setup,/setFocused|const editing=|!editing&&|onFocus=|onBlur=/);
  assert.match(setup,/<footer className="setup-footer">[\s\S]*?Clear Fields[\s\S]*?Confirm &amp; Continue<\/button><\/footer>/);
  assert.match(setup,/<input type="date" value=\{draft.date\}/);
  assert.match(css,/\.setup-screen\{[^}]*grid-template-rows:auto minmax\(0,1fr\) auto/);
  assert.match(css,/\.setup-date input\[type=date\]\{[^}]*justify-self:center;text-align:center/);
  assert.match(css,/::-webkit-date-and-time-value\{text-align:center/);
});

test("Setup omissions use one explicit compact warning without changing validation or local registration boundary",()=>{
  const setup=read("screens/inspection_setup/InspectionSetup.tsx"),css=read("styles/inspection-setup.css");
  assert.doesNotMatch(setup,/setDialog\("critical"\)|Confirm critical omissions|TEST preview only|local TEST draft\./);
  assert.match(setup,/missing\.critical\.length\|\|missing\.noncritical\.length\)setDialog\("omissions"\)/);
  assert.match(setup,/const critical=\[\.\.\.criticalFields,\.\.\.photos\.map/);
  assert.match(setup,/missing\.criticalFields\.join\(", "\)/);
  assert.match(setup,/Identification photos unverified/);
  assert.match(setup,/missing\.noncritical\.join\(", "\)/);
  assert.match(setup,/onClick=\{\(\)=>\{close\(\);onContinue\(\{\.\.\.draft\},destination\);\}\}>Continue anyway/);
  assert.match(setup,/No inspection will be registered/);
  assert.match(css,/\.setup-dialog h2\{color:#fb923c;font-size:clamp\(22px/);
  assert.doesNotMatch(css,/\.setup-omissions ul|\.setup-omissions li/);
});
test("Motion reset uses existing LIVE diagnosis and ownership; receipt is not clearance",()=>{
  const panel=read("screens/system_status/StatusPanels.tsx");
  const runtime=read("store/DataRuntimeProvider.tsx");
  const motion=panel.slice(panel.indexOf("export function MotionPanel"),panel.indexOf("const VISION_CAMERAS"));
  assert.match(motion,/motionDiagnostics\(current\?motion.records\[MOTION_STATUS_ID\]:null\)/);
  assert.match(motion,/diagnostic\?\.phase==="FAULT"&&diagnostic.fault!=="NONE"/);
  assert.match(motion,/diagnostic.running&&diagnostic.controlReady&&diagnostic.faultRearmReady/);
  assert.match(motion,/control.connected&&!!control.view\?\.owned/);
  assert.match(motion,/disabled=\{!resetAllowed\|\|reset\?\.phase==="SENDING"\}/);
  assert.match(motion,/data-tone=\{resetTone\}/);
  assert.match(motion,/"Resetting…":fault\?"Reset":resetTone==="green"\?"No faults"/);
  assert.ok(motion.indexOf('className="motion-reset-button"')>motion.indexOf('className="chassis-grid rover-top"'));
  assert.ok(motion.indexOf('className="motion-reset-button"')<motion.indexOf("Raw ESC feedback"));
  assert.match(motion,/Current LIVE fault is authoritative/);
  assert.match(runtime,/resetMotionFault:\(\)=>sessionState.workAllowed&&!!controlStream/);
  assert.doesNotMatch(motion,/setInterval|fetch\(/);
});

test("manual geometry expands only the Motion and Slide pads without moving the HUD anchors",()=>{
  const controls=read("components/controls/PreviewControls.tsx"),css=read("styles/working-hud.css");
  assert.match(controls,/kind === "ptz" \? 40 \* scale : manualThrow/);
  assert.match(controls,/const offset = slide \? zero/);
  assert.match(controls,/curve.current.sample\(dx\/o.limit,dy\/o.limit,o.limit\)/);
  assert.match(controls,/shapeSlide\(dx\/o.limit,o.limit\)/);
  assert.match(css,/\.motion \.pad-hit\{width:clamp\(64px,8vw,100px\)/);
  assert.match(css,/\.slide \.pad-hit\{width:min\(100%,clamp\(80px,10vw,112px\)\)/);
  assert.match(css,/\.motion-anchor\{left:14.5%\}\.ptz-anchor\{left:85.5%\}/);
});
