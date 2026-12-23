import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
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
  assert.match(ui,/submitted.current=true/);
});
