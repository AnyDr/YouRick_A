import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {MultipartReader, CAMERAS, previewState} from "../frontend/src/services/previewVideo.ts";

const G1="53a153a8-d5f7-44b9-9db4-76f9151e82a1",G2="e3547d10-27f0-4576-88da-12e98f09d2e8";
const enc=new TextEncoder(), jpeg=Uint8Array.of(255,216,42,255,217);
const part=(seq,gen=G2,length=5)=>Buffer.concat([Buffer.from(
  "--yorik-preview-frame\r\nContent-Type: image/jpeg\r\nContent-Length: "+length+
  "\r\nX-Preview-Sequence: "+seq+"\r\nX-Preview-Generation: "+gen+
  "\r\nX-Worker-Generation: "+G1+"\r\n\r\n"),jpeg,Buffer.from("\r\n")]);
const end=Buffer.from("--yorik-preview-frame--\r\n");
function reader(bytes,chunk=7) {
  let i=0;
  return new MultipartReader(new ReadableStream({pull(controller){
    if(i===bytes.length){controller.close();return;}
    const next=bytes.subarray(i,i+chunk);i+=next.length;controller.enqueue(next);
  }}).getReader());
}
test("multipart fragmented boundaries, headers and JPEG; skip sequence without replay",async()=>{
  const stream=reader(Buffer.concat([part(1),part(5),end]),1);
  assert.deepEqual((await stream.next()).jpeg,jpeg);
  assert.equal((await stream.next()).sequence,5);
  assert.equal(await stream.next(),null);
});
test("multiple frames in one input chunk",async()=>{
  const stream=reader(Buffer.concat([part(1),part(2),end]),8192);
  assert.equal((await stream.next()).sequence,1);
  assert.equal((await stream.next()).sequence,2);
  assert.equal(await stream.next(),null);
});
test("duplicate or changed generation fails closed",async()=>{
  for(const other of [part(1),part(2,G1)]){
    const stream=reader(Buffer.concat([part(1),other,end]));
    await stream.next();await assert.rejects(()=>stream.next(),/Invalid frame metadata/);
  }
});
test("oversized and truncated JPEG or header rejected",async()=>{
  await assert.rejects(()=>reader(part(1,G2,524289)).next(),/Invalid frame metadata/);
  await assert.rejects(()=>reader(part(1).subarray(0,-4)).next(),/Truncated/);
  await assert.rejects(()=>reader(enc.encode("--yorik-preview-frame\r\n"+"x".repeat(300)+"\r\n")).next(),/Oversized/);
});
test("five local slots and status readiness is not a displayed frame",()=>{
  assert.deepEqual(CAMERAS,["CAM01","CAM02","CAM03","CAM04","CAM05"]);
  assert.equal(previewState("STREAMING"),"CONNECTING");
  assert.equal(previewState("PAUSED"),"PAUSED");
  assert.equal(previewState("STOPPED"),"UNAVAILABLE");
  assert.equal(previewState("ERROR"),"ERROR");
});

test("Main HUD reserves its background for CAM05 and never mounts the BENCH camera selector",()=>{
  const main=readFileSync(new URL("../frontend/src/screens/main_hud/MainHUD.tsx",import.meta.url),"utf8");
  assert.doesNotMatch(main,/LivePreview|CameraFeed|VIDEO_PATH|STATUS_PATH|CAM01|CAM02|CAM03|CAM04/);
  assert.match(main,/import backdrop from "\.\.\/\.\.\/assets\/test-camera\.svg"/);
  assert.match(main,/CAM05 · TEST IMAGE · NO LIVE VIDEO/);
  assert.match(main,/role==="OBSERVER"[\s\S]*?<CoursePlaceholder reticle=\{false\}\/>/);
  assert.match(main,/<CoursePlaceholder reticle=\{showReticle\}\/>/);
  assert.match(main,/capture-action" disabled/);
});
