import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {powerPhase,powerCapabilityReady} from "../frontend/src/components/dialogs/powerProgress.ts";
import {slideOffset,slideReleased} from "../frontend/src/components/dialogs/powerSlide.ts";

test("power slide requires matching pointer and near-full upward travel on release",()=>{
  const drag={id:1,y:200,travel:100};
  assert.equal(slideOffset(drag,250),0);
  assert.equal(slideOffset(drag,0),100);
  assert.equal(slideReleased(drag,1,106,false),false);
  assert.equal(slideReleased(drag,1,105,false),true);
  assert.equal(slideReleased(drag,2,0,false),false);
  assert.equal(slideReleased(drag,1,0,true),false);
  assert.equal(slideReleased(null,1,0,false),false);
  assert.equal(slideReleased({...drag,travel:0},1,0,false),false);
  assert.equal(slideReleased(drag,1,NaN,false),false);
});

test("power UI wiring has distinct restart slide and additional shutdown confirmation",()=>{
  const ui=readFileSync(new URL("../frontend/src/components/dialogs/PowerDialog.tsx",import.meta.url),"utf8");
  assert.match(ui,/action="shutdown"[^>]+onComplete=\{\(\)=>setConfirm\(true\)\}/);
  assert.match(ui,/action="reboot"[^>]+onComplete=\{\(\)=>submit\("reboot"\)\}/);
  assert.match(ui,/onClick=\{\(\)=>submit\("shutdown"\)\}/);
  assert.match(ui,/onPointerUp=\{end\}/);
  assert.match(ui,/onPointerCancel=\{reset\}/);
  assert.match(ui,/onLostPointerCapture=\{reset\}/);
  const owner=readFileSync(new URL("../frontend/src/components/dialogs/PowerProgressProvider.tsx",import.meta.url),"utf8");
  assert.match(owner,/if\(operation.current!==null/);
  assert.match(owner,/operation.current=id/);
  assert.match(ui,/progress.begin\(action\)/);
});


const ready={state:"AUTHENTICATED",workAllowed:true,connected:true,bootId:"old"};
test("power progress requires new boot and authorized synchronized state",()=>{
  const phase=(receipt,expired,observation)=>powerPhase("reboot","old",receipt,expired,observation);
  assert.equal(phase("SENDING",false,ready),"SENT");
  assert.equal(phase("ACCEPTED",false,ready),"WAIT_REBOOT");
  assert.equal(phase("UNCONFIRMED",true,ready),"UNCHANGED");
  assert.equal(phase("ACCEPTED",true,ready),"UNCHANGED");
  assert.equal(phase("ACCEPTED",true,{...ready,bootId:null}),"UNCHANGED");
  assert.equal(phase("ACCEPTED",true,{...ready,connected:false,workAllowed:false}),"WAIT_CONNECTION");
  assert.equal(phase("UNCONFIRMED",true,{...ready,state:"AUTH_REQUIRED",workAllowed:false,connected:false,bootId:null}),"AUTH_REQUIRED");
  assert.equal(phase("UNCONFIRMED",true,{...ready,bootId:"new",workAllowed:false}),"SYNCING");
  assert.equal(phase("UNCONFIRMED",true,{...ready,bootId:"new"}),"RESTORED");
  assert.equal(phase("REJECTED",false,ready),"REJECTED");
});
test("loss of network does not confirm shutdown",()=>{
  assert.equal(powerPhase("shutdown","old","ACCEPTED",false,ready),"SHUTDOWN_WAIT");
  assert.equal(powerPhase("shutdown","old","ACCEPTED",true,{...ready,connected:false,workAllowed:false}),"SHUTDOWN_OFFLINE");
  assert.equal(powerPhase("shutdown","old","UNCONFIRMED",true,ready),"UNCHANGED");
});

test("logical ownership is insufficient for isolated Power admission",()=>{
  assert.equal(powerCapabilityReady(true,"DISABLED",false),false);
  assert.equal(powerCapabilityReady(true,"UNAVAILABLE",false),false);
  assert.equal(powerCapabilityReady(true,"READY",true),false);
  assert.equal(powerCapabilityReady(false,"READY",false),false);
  assert.equal(powerCapabilityReady(true,"READY",false),true);
});
