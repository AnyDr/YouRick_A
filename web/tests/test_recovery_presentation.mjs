import assert from "node:assert/strict";
import test from "node:test";
import {readFileSync} from "node:fs";
import {recoveryView,workEntryAction} from "../frontend/src/components/dialogs/recoveryPresentation.ts";

const session=(patch={})=>({state:"CHECKING",pending:false,logoutRequested:false,confirmedAccess:false,canLogout:false,workAllowed:false,retryAvailable:false,initialExhausted:false,outageMs:0,message:"",...patch});
const link=(patch={})=>({status:"STOPPED",mode:"INITIAL",retryAvailable:false,attempts:0,outageMs:0,failure:null,closeCode:null,hello:null,streamId:null,...patch});
const auth=(patch={})=>session({state:"AUTHENTICATED",confirmedAccess:true,...patch});
const connected=link({status:"CONNECTED"});
const operational=link({status:"CONNECTED",mode:"OPERATIONAL"});

test("initial status uses owner timing but cannot create Retry permission",()=>{
  assert.match(recoveryView(session(),link(),null,false).heading,/SEARCHING/);
  let view=recoveryView(session({state:"UNAVAILABLE",outageMs:10000}),link(),null,false);
  assert.match(view.heading,/ROBOT UNAVAILABLE/);assert.equal(view.retryAvailable,false);
  view=recoveryView(session({state:"UNAVAILABLE",outageMs:70000}),link(),null,false);
  assert.equal(view.initialNotice,false);assert.equal(view.retryAvailable,false);
});
test("initial HTTPS exhaustion shows notice; owner restart clears it",()=>{
  const stopped=session({state:"UNAVAILABLE",initialExhausted:true,retryAvailable:true,outageMs:60000});
  let view=recoveryView(stopped,link(),null,false);
  assert.equal(view.destination,"STARTUP");assert.equal(view.initialNotice,true);assert.equal(view.retryAvailable,true);
  view=recoveryView(session(),link(),null,false);
  assert.equal(view.initialNotice,false);assert.equal(view.retryAvailable,false);
});
test("initial WSS exhaustion is distinct from synchronization failure and close fence",()=>{
  const stopped=link({status:"RETRY_REQUIRED",outageMs:60000,failure:"TIMEOUT"});
  assert.equal(recoveryView(auth(),stopped,null,false).initialNotice,true);
  assert.equal(recoveryView(auth(),stopped,null,false).retryAvailable,false);
  assert.equal(recoveryView(auth({retryAvailable:true}),stopped,null,false).retryAvailable,true);
  const sync=recoveryView(auth({retryAvailable:true}),link(),{stage:"WSS_SYNC",kind:"REGISTRY"},false);
  assert.equal(sync.initialNotice,false);assert.equal(sync.heading,"SYNCHRONIZATION FAILED");assert.equal(sync.retryAvailable,true);
});
test("initial authorization or open socket alone cannot enter work; synchronized session can",()=>{
  assert.equal(recoveryView(auth(),connected,null,false).destination,"STARTUP");
  assert.equal(recoveryView(auth(),connected,null,false).heading,"SYNCHRONIZING");
  assert.equal(recoveryView(auth({workAllowed:true}),operational,null,false).destination,"WORK");
});
test("operational failure retains working destination, uses owner Retry and cannot unlock on Hello",()=>{
  const lost=link({mode:"OPERATIONAL",status:"RECONNECTING",outageMs:70000,failure:"CLOSED"});
  let view=recoveryView(auth(),lost,null,true);
  assert.equal(view.destination,"RECOVERY");assert.equal(view.retryAvailable,false);assert.equal(view.initialNotice,false);
  view=recoveryView(auth({retryAvailable:true}),lost,null,true);
  assert.equal(view.retryAvailable,true);assert.equal(view.elapsedMs,70000);
  assert.equal(recoveryView(auth(),operational,null,true).destination,"RECOVERY");
  assert.equal(recoveryView(auth({workAllowed:true}),operational,null,true).destination,"WORK");
});
test("HTTPS loss retains recovery despite healthy State and restores only after combined confirmation",()=>{
  const view=recoveryView(auth({state:"UNAVAILABLE",outageMs:3000}),operational,null,true);
  assert.equal(view.destination,"RECOVERY");assert.equal(view.diagnostic,"HTTPS · SESSION UNAVAILABLE");
});
test("confirmed revoke or logout supersedes old exhaustion and blocks work; Registry denial is not logout",()=>{
  for(const s of [session({state:"AUTH_REQUIRED",retryAvailable:true,initialExhausted:true}),auth({logoutRequested:true,retryAvailable:true})]){
    const view=recoveryView(s,link({status:"RETRY_REQUIRED"}),null,true);
    assert.equal(view.destination,"STARTUP");assert.equal(view.initialNotice,false);assert.equal(view.retryAvailable,false);
  }
  const denied=recoveryView(auth({confirmedAccess:false,retryAvailable:true}),link(),null,true);
  assert.equal(denied.destination,"RECOVERY");assert.equal(denied.heading,"DATA ACCESS DENIED");assert.equal(denied.retryAvailable,true);
});
const read=p=>readFileSync(new URL("../frontend/src/"+p,import.meta.url),"utf8");
test("startup footer, notice lifetime and work lock mounted with WSS",()=>{
  const startup=read("screens/startup/StartupScreen.tsx"),ui=read("components/dialogs/ConnectionRecovery.tsx"),main=read("app/main.tsx");
  assert.match(startup,/className="startup-login"/);
  assert.match(startup,/logoutRequested&&<button[^>]+>Retry logout<\/button>/);
  assert.match(startup,/className="startup-retry"/);
  assert.match(startup,/onObserve=\{session==="AUTH_REQUIRED"&&!logoutRequested\?onObserve:undefined\}/);
  assert.match(startup,/recovery\?\.initialNotice&&!pinOpen&&<InitialConnectionNotice\/>/);
  assert.match(ui,/if\(dismissed\)return null/);assert.match(ui,/onClick=\{\(\)=>setDismissed\(true\)\}/);
  assert.match(ui,/inert=\{blocked\}/);assert.match(ui,/>\{children\}<\/div>/);
  assert.match(ui,/WorkInputBlocked.Provider value=\{blocked\}/);
  assert.doesNotMatch(ui,/setTimeout|setInterval|\bfetch\(|new WebSocket/);
  assert.match(main,/<WssDataRuntimeProvider><PowerProgressProvider><App/);assert.match(main,/<RecoveryBoundary view=\{recovery\}/);
});
test("gesture owners cancel holds, slider and media pointer state when blocked (source wiring)",()=>{
  const controls=read("components/controls/PreviewControls.tsx"),light=read("screens/lighting_control/LightingControl.tsx"),media=read("screens/media_viewer/MediaViewer.tsx");
  assert.match(controls,/useLayoutEffect\(\(\) => \{ if \(unavailable\) release\(true\)/);
  assert.match(controls,/useLayoutEffect\(\(\) => \{ cancel\(\); \}, \[label, unavailable, duration\]/);
  assert.match(controls,/holdToken.current!==token/);assert.match(controls,/holdToken.current = null/);
  assert.match(light,/useLayoutEffect\(\(\)=>\{end\(\);\},\[blocked,control.view\?\.generation\]\)/);assert.match(light,/disabled=\{disabled\|\|blocked\}/);
  assert.match(media,/pointers.current.clear\(\);gesture.current=null;lastTap.current=null;setDrawing\(null\)/);
  assert.match(media,/releasePointerCapture\(id\)/);assert.match(media,/video.current\?\.pause\(\)/);
});

test("shell entry requires combined readiness, not just session or Hello",()=>{
  assert.equal(workEntryAction(auth(),2,null,false),"KEEP");
  assert.equal(workEntryAction(auth({workAllowed:true}),2,null,false),"ENTER");
});
test("same context recovery retains work; changed context requires fresh setup",()=>{
  assert.equal(workEntryAction(auth(),2,2,false),"KEEP");
  assert.equal(workEntryAction(auth({workAllowed:true}),2,2,false),"KEEP");
  assert.equal(workEntryAction(auth(),3,2,false),"KEEP");
  assert.equal(workEntryAction(auth({workAllowed:true}),3,2,false),"REENTER");
});
test("explicit return requires fresh combined readiness; confirmed revoke overrides return",()=>{
  assert.equal(workEntryAction(auth({state:"CHECKING",pending:true}),2,2,true),"KEEP");
  assert.equal(workEntryAction(auth({workAllowed:true}),2,2,true),"RESUME");
  assert.equal(workEntryAction(session({state:"AUTH_REQUIRED"}),2,2,true),"RESET");
  assert.equal(workEntryAction(auth({logoutRequested:true}),2,2,true),"RESET");
});
test("network diagnostics name State transport and do not invent latency; Vite preserves local Origin",()=>{
  const panel=read("screens/system_status/StatusPanels.tsx");
  assert.match(panel,/State link",link.status/);assert.match(panel,/State synchronization",status/);
  assert.match(panel,/N\/A · pushed State/);assert.doesNotMatch(panel,/HTTP preview|HTTP request time/);
  const config=readFileSync(new URL("../frontend/vite.config.ts",import.meta.url),"utf8");
  assert.match(config,/"\/api\/v1"/);assert.match(config,/"\/ws\/v1\/state".*ws: true, changeOrigin: false/);
});

test("confirmed role rotation shows neutral synchronization while retaining work lock; real losses take priority",()=>{
  const rotating=auth({role:"DEVELOPER",roleSynchronizing:true});
  for(const status of ["STOPPED","CONNECTING","RECONNECTING","CONNECTED"]){
    const view=recoveryView(rotating,link({status}),null,true);
    assert.equal(view.heading,"AUTHORIZING DEVELOPER");
    assert.equal(view.destination,"RECOVERY");assert.equal(view.authorizing,true);
  }
  assert.equal(recoveryView(rotating,link({status:"RECONNECTING",failure:"CLOSED"}),null,true).heading,"CONNECTION LOST");
  assert.equal(recoveryView({...rotating,state:"UNAVAILABLE"},connected,null,true).heading,"CONNECTION LOST");
  assert.equal(recoveryView({...rotating,confirmedAccess:false},connected,null,true).heading,"DATA ACCESS DENIED");
  assert.equal(recoveryView({...rotating,workAllowed:true},operational,null,true).destination,"WORK");
});

test("normal authentication and synchronized status need no redundant detail; recovery retains messages",()=>{
  const ready=recoveryView(auth({workAllowed:true}),operational,null,true);
  assert.equal(ready.heading,"SESSION SYNCHRONIZED");
  assert.equal(ready.detail,"");
  assert.equal(ready.destination,"WORK");
  const login=recoveryView(session({state:"AUTH_REQUIRED"}),link(),null,false);
  assert.equal(login.heading,"AUTHENTICATION REQUIRED");
  assert.equal(login.detail,"");
  assert.equal(login.destination,"STARTUP");
  assert.match(recoveryView(auth(),link({status:"RECONNECTING",mode:"OPERATIONAL"}),null,true).detail,/Reconnecting/);
  assert.match(recoveryView(auth({logoutRequested:true}),link(),null,true).detail,/Retry logout/);
  const startup=read("screens/startup/StartupScreen.tsx");
  assert.doesNotMatch(startup,/Preview only · Robot state unknown|Backend reachable · Login to continue/);
  assert.match(startup,/connectionDetail&&<p>\{connectionDetail\}<\/p>/);
  const lighting=read("screens/lighting_control/LightingControl.tsx");
  assert.doesNotMatch(lighting,/lighting-note|TEST values are local drafts/);
  assert.match(lighting,/<h1>Lighting Control<\/h1>/);
  assert.doesNotMatch(lighting,/preview-tag/);
});

test("development reminders are absent without masking test sources or control state",()=>{
  const startup=read("screens/startup/StartupScreen.tsx");
  assert.match(startup,/className="opening-sign"/);
  assert.match(startup,/<h2>OPENING SOON<\/h2>/);
  assert.match(startup,/<p>Some assembly required\.<\/p>/);
  assert.match(startup,/AUTHENTICATION REQUIRED/);
  const developer=read("screens/developer_console/DeveloperConsole.tsx");
  assert.doesNotMatch(developer,/TEST PREVIEW|developer-test|system-footer/);
  assert.match(developer,/Developer authorized/);
  assert.match(developer,/Control Lease held/);
  assert.match(developer,/physical motion state unknown/);
  const status=read("screens/system_status/StatusPanels.tsx");
  assert.doesNotMatch(status,/Development preview/);
  assert.match(status,/NOT QUALIFIED/);
  assert.match(status,/Wheel Profile · TEST/);
  assert.match(read("screens/main_hud/MainHUD.tsx"),/CAM05 · TEST IMAGE · NO LIVE VIDEO/);
  assert.match(read("screens/inspection_archive/InspectionArchive.tsx"),/Storage catalogue · TEST/);
  assert.match(read("components/navigation/StatusTray.tsx"),/TEST volume/);
});
