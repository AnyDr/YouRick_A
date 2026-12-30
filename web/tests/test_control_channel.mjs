import test from "node:test";
import assert from "node:assert/strict";
import {registerHooks} from "node:module";
const hook=registerHooks({resolve(specifier,context,next){return next(context.parentURL?.endsWith("/controlChannel.ts")&&["./stateProtocol","./manualMotion"].includes(specifier)?specifier+".ts":specifier,context);}});
const {ControlChannel}=await import("../frontend/src/services/controlChannel.ts");hook.deregister();

const groupPreset={preset_id:"L09_FAST",preset_revision:1,camera_ids:["CAM01"],resolution:[4608,2592],exposure_us:50000,analogue_gain:1.123,colour_gains:[2.30,1.35]};

function fixture(){
  const sockets=[],timers=new Map();let id=0,now=0;
  const channel=new ControlChannel({origin:"https://192.168.10.2:8000",onChange:()=>{},
    createSocket:url=>{const s={url,readyState:1,sent:[],close(){this.readyState=3;},send(raw){this.sent.push(JSON.parse(raw));}};sockets.push(s);return s;},
    now:()=>now,schedule:(cb,ms)=>{timers.set(++id,{cb,due:now+ms});return id;},cancel:id=>timers.delete(id)});
  const fire=()=>{assert.ok(timers.size>0);const [key,x]=[...timers].sort((a,b)=>a[1].due-b[1].due)[0];timers.delete(key);now=x.due;x.cb();};
  const advance=ms=>{const end=now+ms;while([...timers.values()].some(t=>t.due<=end))fire();now=end;};
  const stream="1".repeat(32),generation="2".repeat(32),lease="3".repeat(32),stateStream="4".repeat(32);
  const msg=(type,seq,payload,s=sockets.at(-1))=>s.onmessage({data:JSON.stringify({version:"1.0",type,stream_id:stream,seq,payload})});
  const view=(owned=true,other={})=>({state:owned?"HELD":"INHIBITED",generation,lease_id:owned?lease:null,owner_role:owned?"INSPECTOR":null,owned,link_warning:false,reason:"INITIAL",protection_active:false,accepted:true,hardware_dispatch:false,reserved_role:null,reservation_seconds:null,...other});
  channel.start(stateStream);
  msg("control.hello",1,{hardware_dispatch:false,capture_presets:[groupPreset]});
  assert.equal(sockets[0].sent[0].type,"control.bind");
  assert.equal(sockets[0].sent[0].payload.state_stream,stateStream);
  return {channel,sockets,timers,fire,advance,jump:ms=>{now+=ms;},msg,view,generation,lease};
}
test("bind, owner heartbeat and single outstanding request; no client-side acquisition replay on recovery",()=>{
  const f=fixture(),{channel,sockets,fire,msg,view}=f;
  msg("control.snapshot",2,view());
  assert.equal(channel.snapshot.view.owned,true);
  fire();assert.equal(sockets[0].sent.at(-1).type,"control.heartbeat");
  assert.equal(sockets[0].sent.at(-1).payload.sequence,1);
  msg("control.snapshot",3,view());
  fire();assert.equal(sockets[0].sent.at(-1).payload.sequence,2);
  sockets[0].onclose();assert.equal(channel.snapshot.view,null);
  fire();msg("control.hello",1,{hardware_dispatch:false});
  msg("control.snapshot",2,view(false));
  for(let seq=3;seq<8;seq++){f.advance(1000);msg("control.liveness",seq,{});}
  assert.deepEqual(sockets.at(-1).sent.map(x=>x.type),["control.bind"]);
  assert.equal(sockets.at(-1).sent.some(x=>x.type==="control.take"),false);
  channel.stop();assert.equal(f.timers.size,0);
});
test("push cannot acknowledge a pending action or reset its timeout; no replay",()=>{
  let f=fixture();f.msg("control.snapshot",2,f.view(false));
  assert.equal(f.channel.take(),true);assert.equal(f.channel.take(),false);
  f.msg("control.update",3,f.view(false,{state:"TRANSFER_PENDING",generation:"5".repeat(32)}));
  assert.equal(f.channel.snapshot.action.phase,"pending");
  f.msg("control.liveness",4,{});
  f.msg("control.snapshot",5,f.view(true,{generation:"6".repeat(32),owner_role:"DEVELOPER"}));
  assert.equal(f.channel.snapshot.action.phase,"confirmed");f.channel.stop();
  f=fixture();f.msg("control.snapshot",2,f.view(false));assert.equal(f.channel.take(),true);
  f.msg("control.liveness",3,{});f.advance(1500);
  assert.equal(f.channel.snapshot.action.phase,"unconfirmed");
  f.fire();f.msg("control.hello",1,{hardware_dispatch:false});f.msg("control.snapshot",2,f.view(false));
  assert.equal(f.sockets[1].sent.length,1);f.channel.stop();
});
test("queued release is fenced when an update intervenes during heartbeat",()=>{
  const f=fixture();f.msg("control.snapshot",2,f.view(true,{owner_role:"DEVELOPER"}));f.fire();
  assert.equal(f.channel.release(),true);
  f.msg("control.update",3,f.view(false,{generation:"5".repeat(32)}));
  assert.equal(f.channel.snapshot.busy,true);
  f.msg("control.snapshot",4,f.view(false,{generation:"5".repeat(32),accepted:false}));
  assert.equal(f.channel.snapshot.action.phase,"denied");
  assert.deepEqual(f.sockets[0].sent.map(x=>x.type),["control.bind","control.heartbeat"]);f.channel.stop();
});
test("malformed server snapshot clears local authority",()=>{
  const f=fixture();
  f.msg("control.snapshot",2,f.view(true,{hardware_dispatch:true}));
  assert.equal(f.channel.snapshot.view,null);f.channel.stop();
});

test("action feedback is server-confirmed and survives independent updates",()=>{
  const f=fixture();f.msg("control.snapshot",2,f.view(false));
  assert.equal(f.channel.take(),true);
  assert.equal(f.channel.snapshot.action.phase,"pending");
  f.msg("control.snapshot",3,f.view(true,{generation:"5".repeat(32),owner_role:"DEVELOPER"}));
  assert.equal(f.channel.snapshot.action.phase,"confirmed");
  f.fire();f.msg("control.snapshot",4,f.view(true,{generation:"5".repeat(32),owner_role:"DEVELOPER"}));
  assert.equal(f.channel.snapshot.action.phase,"confirmed");
  assert.equal(f.channel.release(),true);
  f.msg("control.snapshot",5,f.view(true,{generation:"5".repeat(32),owner_role:"DEVELOPER",accepted:false}));
  assert.equal(f.channel.snapshot.action.phase,"denied");
  f.channel.stop();
});
test("reserve snapshot never authorizes or sends a take",()=>{
  const f=fixture();f.msg("control.snapshot",2,f.view(false,{state:"RESERVED",reserved_role:"DEVELOPER",reservation_seconds:179}));
  assert.equal(f.channel.snapshot.view.reservation_seconds,179);
  assert.equal(f.channel.take(),false);
  f.advance(1000);assert.equal(f.channel.snapshot.view.reservation_seconds,178);
  f.msg("control.liveness",3,{});f.advance(1000);
  assert.equal(f.channel.snapshot.view.reservation_seconds,177);
  assert.deepEqual(f.sockets[0].sent.map(x=>x.type),["control.bind"]);
  f.msg("control.update",4,f.view(false,{state:"RESERVED",reserved_role:"DEVELOPER",reservation_seconds:181}));
  assert.equal(f.channel.snapshot.view,null);f.channel.stop();
});

const {controlStatus,reservationTime}=await import("../frontend/src/services/controlPresentation.ts");
test("one server-derived status for all screens; no false override on Developer standby",()=>{
  const f=fixture();f.msg("control.snapshot",2,f.view(false,{state:"HELD",owner_role:"INSPECTOR"}));
  assert.equal(controlStatus("DEVELOPER",f.channel.snapshot),"STANDBY");
  f.msg("control.update",3,f.view(false,{state:"HELD",owner_role:"DEVELOPER"}));
  assert.equal(controlStatus("INSPECTOR",f.channel.snapshot),"OVERRIDDEN");
  f.msg("control.update",4,f.view(false,{state:"RESERVED",reserved_role:"DEVELOPER",reservation_seconds:180}));
  assert.equal(controlStatus("INSPECTOR",f.channel.snapshot),"RESERVED");
  assert.equal(reservationTime(f.channel.snapshot.view.reservation_seconds),"03:00");
  f.msg("control.update",5,f.view(true,{owner_role:"INSPECTOR"}));
  assert.equal(controlStatus("INSPECTOR",f.channel.snapshot),"CONTROL");
  f.sockets[0].onclose();assert.equal(controlStatus("INSPECTOR",f.channel.snapshot),"LOST");
  f.channel.stop();
});

test("Control diagnostics separate protocol, transport, authority and deadlines; valid rebind clears failure",()=>{
  const f=fixture();
  f.msg("control.snapshot",2,f.view(true,{generation:"malformed"}));
  assert.equal(f.channel.snapshot.failure,"PROTOCOL");
  f.fire();f.msg("control.hello",1,{hardware_dispatch:false});f.msg("control.snapshot",2,f.view());
  assert.equal(f.channel.snapshot.failure,null);
  for(const [code,cause] of [[4002,"AUTHORITY_UNAVAILABLE"],[4001,"TIMEOUT"],[1011,"TRANSPORT"],[1008,"SESSION_OR_STREAM_FENCE"],[1002,"PROTOCOL"],[1006,"TRANSPORT"]]){
    f.sockets.at(-1).onclose({code});
    assert.equal(f.channel.snapshot.failure,cause);
    f.fire();f.msg("control.hello",1,{hardware_dispatch:false});f.msg("control.snapshot",2,f.view());
  }
  f.fire();f.fire();assert.equal(f.channel.snapshot.failure,"TIMEOUT");
  f.channel.stop();assert.equal(f.channel.snapshot.failure,null);
});

test("non-owner liveness timeout clears view; zero countdown is not authority",()=>{
  const f=fixture();f.msg("control.snapshot",2,f.view(false,{state:"RESERVED",reserved_role:"DEVELOPER",reservation_seconds:1}));
  f.advance(1000);assert.equal(f.channel.snapshot.view.reservation_seconds,0);
  assert.equal(f.channel.take(),false);
  f.advance(2000);assert.equal(f.channel.snapshot.view,null);assert.equal(f.channel.snapshot.failure,"TIMEOUT");
  f.channel.stop();assert.equal(f.timers.size,0);
});
test("stable liveness cannot postpone the owner heartbeat",()=>{
  const f=fixture();f.msg("control.snapshot",2,f.view());f.advance(400);
  f.msg("control.liveness",3,{});f.advance(100);
  assert.equal(f.sockets[0].sent.at(-1).type,"control.heartbeat");
  f.channel.stop();
});

test("late buffered anchor or action ACK cannot revive a local deadline",()=>{
  let f=fixture();f.msg("control.snapshot",2,f.view(false));f.jump(3100);
  f.msg("control.liveness",3,{});assert.equal(f.channel.snapshot.failure,"TIMEOUT");f.channel.stop();
  f=fixture();f.msg("control.snapshot",2,f.view(false));assert.equal(f.channel.take(),true);f.jump(1600);
  f.msg("control.snapshot",3,f.view(true,{owner_role:"DEVELOPER"}));
  assert.equal(f.channel.snapshot.action.phase,"unconfirmed");assert.equal(f.channel.snapshot.view,null);f.channel.stop();
});

test("LIVE capture sends one immutable request, accepts durable receipt independent of heartbeat",()=>{
  const f=fixture(),clock={sch_generation:"8ad21a9c-8260-4b89-8fba-4cfd4dad39c2",monotonic_ns:"1234567890000"};
  f.msg("control.snapshot",2,f.view(true,{capture_clock:clock}));
  assert.equal(f.channel.capture("CAM01",groupPreset),true);
  assert.equal(f.channel.capture("CAM01",groupPreset),false);
  const request=f.sockets[0].sent.at(-1);
  assert.equal(request.type,"control.request");
  assert.equal(request.payload.request_id.split(":")[0],clock.sch_generation);
  assert.equal(request.payload.command_id,"camera.capture");
  f.msg("control.receipt",3,{namespace:"LIVE",request_id:request.payload.request_id,state:"PREPARING"});
  assert.equal(f.channel.snapshot.capture.state,"PREPARING");
  assert.equal(f.channel.snapshot.capture.confirmation_ms,undefined);
  f.fire();assert.equal(f.sockets[0].sent.at(-1).type,"control.heartbeat");
  f.msg("control.receipt",4,{namespace:"LIVE",request_id:request.payload.request_id,state:"COMPLETED",receipt:{
    original_media_id:"b85328f5-ea1f-4fea-80a1-192f62b8a029",metadata_media_id:"d7b1eb1f-d5e2-4d88-a2e2-e93a960aee20"}});
  assert.equal(f.channel.snapshot.capture.original_media_id,"b85328f5-ea1f-4fea-80a1-192f62b8a029");
  assert.equal(f.channel.snapshot.capture.confirmation_ms,500);
  assert.equal(f.channel.snapshot.busy,true);
  f.msg("control.snapshot",5,f.view(true,{capture_clock:clock}));
  f.channel.stop();
});

const groupClock={sch_generation:"8ad21a9c-8260-4b89-8fba-4cfd4dad39c2",monotonic_ns:"1234567890000"};
test("five selected cameras share one bounded intent; per-member durable confirmation; no silent omission",()=>{
  const f=fixture();
  // Rebind with the actual operational catalogue.
  f.sockets[0].onclose();f.fire();f.msg("control.hello",1,{hardware_dispatch:false,capture_presets:[groupPreset]});
  f.msg("control.snapshot",2,f.view(true,{capture_clock:groupClock}));
  assert.deepEqual(f.channel.snapshot.capturePresets,[groupPreset]);
  assert.equal(f.channel.captureGroup(["CAM01","CAM01"],groupPreset),false);
  assert.equal(f.channel.captureGroup(["CAM01","CAM02","CAM03","CAM04","CAM05"],groupPreset),true);
  assert.equal(f.channel.capture("CAM01",groupPreset),false);
  const request=f.sockets.at(-1).sent.at(-1);
  assert.equal(request.type,"control.capture.group");
  const targets=request.payload.targets;
  assert.equal(targets.length,5);
  assert.equal(new Set(targets.map(t=>t.request_id.split(":").slice(0,2).join(":"))).size,1);
  for(const t of targets)assert.equal(t.request_id.split(":")[2],request.payload.group_id.slice(0,-2)+t.camera_id.slice(-2));
  f.msg("control.receipt",3,{namespace:"LIVE",request_id:targets[0].request_id,state:"PREPARING"});
  for(let i=1;i<5;i++)f.msg("control.receipt",3+i,{namespace:"LIVE",request_id:targets[i].request_id,state:"REJECTED",error_code:"CAPABILITY_UNAVAILABLE"});
  assert.equal(f.channel.snapshot.captureGroup.results.filter(r=>r.state==="REJECTED").length,4);
  assert.equal(f.channel.snapshot.captureGroup.settled_ms,undefined);
  f.fire();assert.equal(f.sockets.at(-1).sent.at(-1).type,"control.heartbeat");
  f.msg("control.receipt",8,{namespace:"LIVE",request_id:targets[0].request_id,state:"COMPLETED",receipt:{original_media_id:"b85328f5-ea1f-4fea-80a1-192f62b8a029",metadata_media_id:"d7b1eb1f-d5e2-4d88-a2e2-e93a960aee20"}});
  assert.equal(f.channel.snapshot.captureGroup.results[0].confirmation_ms,500);
  assert.equal(f.channel.snapshot.captureGroup.settled_ms,500);
  f.channel.stop();
});
test("group disconnection queries only unresolved IDs and never replays a capture",()=>{
  const f=fixture();f.sockets[0].onclose();f.fire();f.msg("control.hello",1,{hardware_dispatch:false,capture_presets:[groupPreset]});
  f.msg("control.snapshot",2,f.view(true,{capture_clock:groupClock}));
  assert.equal(f.channel.captureGroup(["CAM01","CAM05"],groupPreset),true);
  const targets=f.sockets.at(-1).sent.at(-1).payload.targets;
  f.msg("control.receipt",3,{namespace:"LIVE",request_id:targets[1].request_id,state:"REJECTED",error_code:"CAPABILITY_UNAVAILABLE"});
  f.sockets.at(-1).onclose();f.fire();f.msg("control.hello",1,{hardware_dispatch:false,capture_presets:[groupPreset]});
  f.msg("control.snapshot",2,f.view(true,{capture_clock:groupClock}));
  assert.deepEqual(f.sockets.at(-1).sent.map(m=>m.type),["control.bind","control.capture.status"]);
  assert.equal(f.sockets.at(-1).sent.at(-1).payload.request_id,targets[0].request_id);
  assert.equal(f.channel.snapshot.captureGroup.results[1].state,"REJECTED");
  f.channel.stop();
});

test("Power uses one SCH request; stale admission and lost transport never replay",()=>{
  const f=fixture(),clock={sch_generation:"12345678-1234-4234-8234-123456789abc",monotonic_ns:"10000000000"};
  const ready={power_available:true,power_block_reason:"",power_operation:null,capture_clock:clock};
  f.msg("control.snapshot",2,f.view(true,{...ready,power_block_reason:"OPERATIONS_PENDING"}));
  assert.equal(f.channel.requestPower("reboot"),null);
  f.msg("control.update",3,f.view(true,ready));
  const rid=f.channel.requestPower("reboot");
  assert.ok(rid);assert.equal(f.sockets[0].sent.at(-1).type,"control.power");
  assert.equal(f.channel.requestPower("shutdown"),null);
  const receipt={namespace:"LIVE",request_id:rid,action:"REBOOT",state:"PREPARING",reason:"WAIT_STORAGE_CONFIRMATION"};
  f.msg("control.power.receipt",4,receipt);
  assert.equal(f.channel.snapshot.power.state,"PREPARING");
  f.sockets[0].onclose();assert.equal(f.channel.snapshot.power.state,"OUTCOME_UNKNOWN");
  f.fire();f.msg("control.hello",1,{hardware_dispatch:false});
  f.msg("control.snapshot",2,f.view(false,{...ready,power_block_reason:"POWER_FENCED",
    power_operation:{...receipt,state:"COMPLETED",reason:"OS_REQUEST_ACCEPTED"}}));
  assert.equal(f.channel.snapshot.power.state,"COMPLETED");
  assert.deepEqual(f.sockets.at(-1).sent.map(x=>x.type),["control.bind"]);
  f.channel.stop();
});

test("older WebKit secure random fallback keeps capture identity valid",()=>{
  const f=fixture(),original=globalThis.crypto;
  Object.defineProperty(globalThis,"crypto",{configurable:true,value:{getRandomValues:b=>original.getRandomValues(b)}});
  try{
    f.msg("control.snapshot",2,f.view(true,{capture_clock:groupClock}));
    assert.equal(f.channel.capture("CAM01",groupPreset),true);
    assert.match(f.sockets[0].sent.at(-1).payload.request_id,/:([0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})$/);
    assert.equal(f.channel.capture("CAM01",groupPreset),false);
    assert.match(f.channel.snapshot.captureError,/Previous capture/);
  }finally{Object.defineProperty(globalThis,"crypto",{configurable:true,value:original});f.channel.stop();}
});
test("bench references are visible but never become live capture targets",()=>{
  const f=fixture(),bench={...groupPreset,preset_id:"L09B_BENCH",label:"6500 K · Bench RAW reference",camera_ids:[]};
  f.sockets[0].onclose();f.fire();f.msg("control.hello",1,{hardware_dispatch:false,capture_presets:[groupPreset,bench]});
  f.msg("control.snapshot",2,f.view(true,{capture_clock:groupClock}));
  assert.deepEqual(f.channel.snapshot.capturePresets,[groupPreset,bench]);
  assert.equal(f.channel.capture("CAM01",bench),false);
  assert.equal(f.channel.captureGroup(["CAM01"],bench),false);
  assert.match(f.channel.snapshot.captureError,/unqualified preset/);
  assert.equal(f.sockets.at(-1).sent.length,1);
  f.channel.stop();
});
test("capture with a stale SCH clock reports why nothing was sent",()=>{
  const f=fixture();f.msg("control.snapshot",2,f.view(true,{capture_clock:groupClock}));
  f.jump(2100);
  assert.equal(f.channel.capture("CAM01",groupPreset),false);
  assert.match(f.channel.snapshot.captureError,/clock unavailable or stale/);
  assert.equal(f.sockets[0].sent.length,1);f.channel.stop();
});

test("configuration CAS sends one intent; reconnect only queries status",()=>{
  const f=fixture();
  f.msg("control.snapshot",2,f.view(true,{capture_clock:groupClock}));
  assert.equal(f.channel.selectPreset(groupPreset,3),true);
  assert.equal(f.channel.selectPreset(groupPreset,3),false);
  const mutation=f.sockets[0].sent.at(-1);
  assert.equal(mutation.type,"control.configuration.select");
  assert.equal(mutation.payload.expected_revision,3);
  assert.equal(f.channel.capture("CAM01",groupPreset),false);
  f.sockets[0].onclose();f.fire();f.msg("control.hello",1,{hardware_dispatch:false,capture_presets:[groupPreset]});
  f.msg("control.snapshot",2,f.view(true,{capture_clock:groupClock}));
  assert.deepEqual(f.sockets.at(-1).sent.map(m=>m.type),["control.bind","control.configuration.status"]);
  assert.equal(f.sockets.at(-1).sent.at(-1).payload.request_id,mutation.payload.request_id);
  f.msg("control.configuration.receipt",3,{request_id:mutation.payload.request_id,state:"COMPLETED",reason:"CONFIGURATION_COMMITTED",active:{preset_id:groupPreset.preset_id,preset_revision:1,revision:4}});
  assert.equal(f.channel.snapshot.configuration.active.revision,4);
  f.channel.stop();
});

function motionFixture(){
  const f=fixture();f.channel.stop();f.channel.start("4".repeat(32));
  f.msg("control.hello",1,{hardware_dispatch:false,motion_test:true});
  f.msg("control.snapshot",2,f.view());
  return f;
}
const motionAnchor=n=>String(n).padStart(32,"0");
test("isolated MAN: first AXES, combined held vector, no admission ACK pacing, immediate release",()=>{
  const f=motionFixture();
  const sent=()=>f.sockets.at(-1).sent.at(-1);
  const input=(pad,phase,x,y)=>f.channel.motionInput(pad,phase,x,y);
  input("motion","down");assert.equal(sent().type,"control.bind");
  input("motion","move",0.25,-0.5);
  const rid=sent().payload.request_id;
  f.msg("control.motion.clock",3,{request_id:rid,code:"CLOCK",anchor:motionAnchor(1)});
  assert.equal(sent().payload.kind,"AXES");
  assert.deepEqual([sent().payload.drive,sent().payload.slide,sent().payload.turn],[0.5,0,-0.25]);
  input("slide","down");input("slide","move",-0.75,0);
  f.advance(40);
  f.msg("control.motion.clock",4,{request_id:rid,code:"CLOCK",anchor:motionAnchor(2)});
  assert.deepEqual([sent().payload.drive,sent().payload.slide,sent().payload.turn],[0.5,0.75,-0.25]);
  input("motion","up");
  f.advance(40);
  f.msg("control.motion.clock",5,{request_id:rid,code:"CLOCK",anchor:motionAnchor(3)});
  assert.deepEqual([sent().payload.drive,sent().payload.slide,sent().payload.turn],[0,0.75,0]);
  assert.equal(sent().payload.sequence,3); // no ACK received
  input("slide","up");
  assert.deepEqual(sent().payload,{generation:f.generation,lease_id:f.lease,request_id:rid,kind:"RELEASE",sequence:4});
  const count=f.sockets.at(-1).sent.length;
  f.msg("control.motion.receipt",6,{request_id:rid,sequence:1,code:"ADMITTED"});
  f.msg("control.motion.clock",7,{request_id:rid,code:"CLOCK",anchor:motionAnchor(4)});
  f.advance(120);input("slide","move",1,0);
  assert.equal(f.sockets.at(-1).sent.length,count);
  f.channel.stop();
});

test("MAN never queues AXES across congestion; latest current vector after drain",()=>{
  const f=motionFixture();
  const sent=()=>f.sockets.at(-1).sent.at(-1);
  f.channel.motionInput("motion","down");f.channel.motionInput("motion","move",0,-1);
  const rid=sent().payload.request_id;
  f.sockets.at(-1).bufferedAmount=400;
  f.msg("control.motion.clock",3,{request_id:rid,code:"CLOCK",anchor:motionAnchor(1)});
  assert.equal(sent().type,"control.motion.clock.request");
  f.channel.motionInput("motion","move",0,-.4);
  f.sockets.at(-1).bufferedAmount=0;f.advance(40);
  f.msg("control.motion.clock",4,{request_id:rid,code:"CLOCK",anchor:motionAnchor(2)});
  assert.equal(sent().payload.drive,.4);
  const count=f.sockets.at(-1).sent.length;
  f.msg("control.motion.clock",5,{request_id:rid,code:"CLOCK",anchor:motionAnchor(2)});
  assert.equal(f.sockets.at(-1).sent.length,count);
  f.channel.motionInput("motion","up");
  assert.equal(sent().payload.kind,"RELEASE");
  f.channel.stop();
});

test("isolated MAN: expired clock, terminal rejection and context loss require deliberate reengagement",()=>{
  const f=motionFixture();
  const sent=()=>f.sockets.at(-1).sent.at(-1);
  f.channel.motionInput("motion","down");f.channel.motionInput("motion","move",0,-1);
  const first=sent().payload.request_id;
  f.advance(101);assert.equal(sent().payload.kind,"RELEASE");
  f.msg("control.motion.clock",3,{request_id:first,code:"CLOCK",anchor:motionAnchor(1)});
  const count=f.sockets.at(-1).sent.length;
  f.channel.motionInput("motion","move",0,-1);assert.equal(f.sockets.at(-1).sent.length,count);
  f.channel.motionInput("motion","up");f.channel.motionInput("motion","down");
  f.channel.motionInput("motion","move",0,-1);
  const second=sent().payload.request_id;assert.notEqual(first,second);
  f.msg("control.motion.clock",4,{request_id:first,code:"CLOCK",anchor:motionAnchor(1)});
  assert.equal(sent().type,"control.motion.clock.request");
  f.msg("control.motion.clock",5,{request_id:second,code:"CLOCK",anchor:motionAnchor(2)});
  assert.equal(sent().payload.kind,"AXES");
  f.msg("control.motion.receipt",6,{request_id:second,sequence:1,code:"MOTION_DENIED"});
  assert.equal(sent().payload.kind,"RELEASE");
  f.channel.motionInput("motion","move",0,-1);assert.equal(sent().payload.kind,"RELEASE");
  f.channel.motionInput("motion","up");f.channel.motionInput("motion","down");
  f.channel.motionInput("motion","move",0,-1);
  const third=sent().payload.request_id;
  f.msg("control.update",7,f.view(false,{generation:"5".repeat(32)}));
  f.msg("control.motion.clock",8,{request_id:third,code:"CLOCK",anchor:motionAnchor(3)});
  assert.equal(sent().type,"control.motion.clock.request");
  f.channel.stop();
});

test("30 intentional neutral cycles reengage immediately, late old receipt cannot cancel new gesture",()=>{
  const f=motionFixture();
  const sent=()=>f.sockets.at(-1).sent.at(-1);
  let seq=2,previous;
  f.channel.motionInput("motion","down");
  for(let n=1;n<=30;n++){
    f.channel.motionInput("motion","move",0,-.8);
    const rid=sent().payload.request_id;
    assert.notEqual(rid,previous);
    if(previous)f.msg("control.motion.receipt",++seq,{request_id:previous,sequence:2,code:"MOTION_UNCONFIRMED"});
    f.msg("control.motion.clock",++seq,{request_id:rid,code:"CLOCK",anchor:motionAnchor(n)});
    assert.equal(sent().payload.kind,"AXES");
    f.channel.motionInput("motion","move",0,0);
    assert.equal(sent().payload.kind,"RELEASE");
    previous=rid;
  }
  f.channel.motionInput("motion","up");f.channel.stop();
});

test("LIVE and unadvertised channels cannot emit MAN input",()=>{
  const f=fixture();f.msg("control.snapshot",2,f.view());
  f.channel.motionInput("motion","down");f.channel.motionInput("motion","move",0,-1);
  assert.equal(f.sockets.at(-1).sent.length,1);f.channel.stop();
});

const speedClock={sch_generation:"8ad21a9c-8260-4b89-8fba-4cfd4dad39c2",monotonic_ns:"1234567890000"};
const speedProfile={revision:1,selected_percent:25,options_percent:[25,50,75,100],wheel_ceiling_rpm:950};
test("Max Speed is a single revision-fenced mutation confirmed only by authoritative readback",()=>{
  const f=fixture(),{channel,msg,view,sockets}=f;
  const state=(p)=>view(true,{capture_clock:speedClock,motion_speed:p});
  msg("control.snapshot",2,state(speedProfile));
  assert.equal(channel.selectMotionSpeed(99,1),false);
  assert.equal(channel.selectMotionSpeed(100,2),false);
  assert.equal(channel.selectMotionSpeed(100,1),true);
  assert.equal(channel.selectMotionSpeed(50,1),false);
  const sent=sockets[0].sent.at(-1);
  assert.equal(sent.type,"control.motion.speed.select");
  assert.equal(sent.payload.expected_revision,1);
  assert.equal(sent.payload.max_speed_percent,100);
  assert.equal(channel.snapshot.view.motion_speed.selected_percent,25);
  msg("control.motion.speed.receipt",3,{request_id:sent.payload.request_id,code:"OK"});
  assert.equal(channel.snapshot.motionSpeedResult.phase,"AWAITING_READBACK");
  assert.equal(channel.snapshot.view.motion_speed.selected_percent,25);
  msg("control.update",4,state({...speedProfile,revision:2,selected_percent:100}));
  assert.equal(channel.snapshot.motionSpeedResult.phase,"CONFIRMED");
  assert.equal(channel.snapshot.view.motion_speed.selected_percent,100);
  channel.stop();
});
test("Boot profile is already selected; legacy or malformed speed profiles fail closed",()=>{
  const f=fixture(),{channel,msg,view,sockets}=f;
  msg("control.snapshot",2,view(true,{capture_clock:speedClock,motion_speed:speedProfile}));
  assert.equal(channel.snapshot.view.motion_speed.selected_percent,25);
  const count=sockets[0].sent.length;
  assert.equal(channel.selectMotionSpeed(25,1),true);
  assert.equal(sockets[0].sent.length,count);
  channel.stop();
  for(const p of [{revision:1,selected_translation_mmps:250,options_mmps:[250,500],wheel_ceiling_rpm:950},
      {...speedProfile,selected_percent:0},{...speedProfile,wheel_ceiling_rpm:1000},
      {...speedProfile,options_percent:[25,50,100]}]){
    const f=fixture();
    f.msg("control.snapshot",2,f.view(true,{capture_clock:speedClock,motion_speed:p}));
    assert.equal(f.channel.snapshot.view,null);
    f.channel.stop();
  }
});
test("Max Speed rejection and disconnect do not replay or create local selection",()=>{
  const f=fixture(),{channel,msg,view,sockets}=f;
  const state=view(true,{capture_clock:speedClock,motion_speed:speedProfile});
  msg("control.snapshot",2,state);
  assert.equal(channel.selectMotionSpeed(50,1),true);
  msg("control.motion.speed.receipt",3,{request_id:sockets[0].sent.at(-1).payload.request_id,code:"MOTION_SPEED_NOT_READY"});
  assert.equal(channel.snapshot.motionSpeedResult.phase,"REJECTED");
  assert.equal(channel.snapshot.view.motion_speed.selected_percent,25);
  assert.equal(channel.selectMotionSpeed(75,1),true);
  sockets[0].onclose();
  assert.equal(channel.snapshot.motionSpeedResult.phase,"UNCONFIRMED");
  f.fire();msg("control.hello",1,{hardware_dispatch:false});msg("control.snapshot",2,state);
  assert.equal(sockets.at(-1).sent.some(x=>x.type==="control.motion.speed.select"),false);
  channel.stop();
});

test("LIVE motion uses selected native capability, no rearm after profile loss",()=>{
  const f=fixture(),{channel,msg,view,sockets}=f;
  const state=(p)=>view(true,{capture_clock:speedClock,...(p?{motion_speed:p}:{})});
  const sent=()=>sockets.at(-1).sent.at(-1);
  msg("control.snapshot",2,state(null));
  channel.motionInput("motion","down");channel.motionInput("motion","move",0,-1);
  assert.equal(sent().type,"control.bind");
  channel.motionInput("motion","up");
  msg("control.update",3,state({...speedProfile,revision:2,selected_percent:25}));
  channel.motionInput("motion","down");channel.motionInput("motion","move",0,-1);
  assert.equal(sent().type,"control.motion.clock.request");
  const rid=sent().payload.request_id;
  msg("control.motion.clock",4,{request_id:rid,code:"CLOCK",anchor:"1".repeat(32)});
  assert.equal(sent().payload.kind,"AXES");
  msg("control.motion.receipt",5,{request_id:rid,sequence:1,code:"ADMITTED"});
  assert.equal(sent().payload.drive,1);
  msg("control.update",6,state(null));
  const count=sockets.at(-1).sent.length;
  msg("control.motion.receipt",7,{request_id:rid,sequence:1,code:"ADMITTED"});
  msg("control.update",8,state({...speedProfile,revision:3,selected_percent:50}));
  channel.motionInput("motion","move",0,-1);
  assert.equal(sockets.at(-1).sent.length,count);
  channel.motionInput("motion","up");channel.motionInput("motion","down");channel.motionInput("motion","move",0,-1);
  assert.equal(sent().type,"control.motion.clock.request");
  assert.notEqual(sent().payload.request_id,rid);
  channel.stop();
});

test("Fault reset is one explicit admission request; held gesture retired and no automatic restart",()=>{
  const f=fixture(),{channel,msg,view,sockets}=f;
  msg("control.snapshot",2,view(true,{capture_clock:speedClock,motion_speed:speedProfile}));
  channel.motionInput("motion","down");channel.motionInput("motion","move",0,-1);
  const old=sockets[0].sent.at(-1).payload.request_id;
  assert.equal(channel.resetMotionFault(),true);
  const reset=sockets[0].sent.at(-1);
  assert.equal(reset.type,"control.motion.fault.reset");
  assert.deepEqual(Object.keys(reset.payload).sort(),["generation","lease_id","request_id"]);
  assert.equal(channel.resetMotionFault(),false);
  assert.equal(channel.selectMotionSpeed(50,1),false);
  const count=sockets[0].sent.length;
  msg("control.motion.clock",3,{request_id:old,code:"CLOCK",anchor:"1".repeat(32)});
  channel.motionInput("motion","move",0,-1);
  assert.equal(sockets[0].sent.length,count);
  msg("control.motion.fault.receipt",4,{request_id:reset.payload.request_id,code:"ADMITTED"});
  assert.equal(channel.snapshot.motionFaultReset.phase,"ADMITTED"); // not confirmed clearance
  channel.motionInput("motion","move",0,-1);
  assert.equal(sockets[0].sent.length,count);
  channel.motionInput("motion","up");channel.motionInput("motion","down");channel.motionInput("motion","move",0,-1);
  assert.equal(sockets[0].sent.at(-1).type,"control.motion.clock.request");
  assert.notEqual(sockets[0].sent.at(-1).payload.request_id,old);
  channel.stop();
});

test("Fault reset denies standby, retains rejection and never retries after disconnect",()=>{
  const f=fixture(),{channel,msg,view,sockets}=f;
  const state=()=>view(true,{capture_clock:speedClock,motion_speed:speedProfile});
  msg("control.snapshot",2,view(false,{capture_clock:speedClock,motion_speed:speedProfile}));
  assert.equal(channel.resetMotionFault(),false);
  msg("control.update",3,state());
  assert.equal(channel.resetMotionFault(),true);
  const first=sockets[0].sent.at(-1).payload.request_id;
  msg("control.motion.fault.receipt",4,{request_id:first,code:"MOTION_RESET_NOT_READY"});
  assert.equal(channel.snapshot.motionFaultReset.phase,"REJECTED");
  assert.equal(channel.resetMotionFault(),true);
  const second=sockets[0].sent.at(-1).payload.request_id;
  msg("control.motion.fault.receipt",5,{request_id:first,code:"ADMITTED"});
  assert.equal(channel.snapshot.motionFaultReset.request_id,second);
  assert.equal(channel.snapshot.motionFaultReset.phase,"SENDING");
  sockets[0].onclose();
  assert.equal(channel.snapshot.motionFaultReset.phase,"UNCONFIRMED");
  f.fire();msg("control.hello",1,{hardware_dispatch:false});msg("control.snapshot",2,state());
  assert.equal(sockets.at(-1).sent.some(x=>x.type==="control.motion.fault.reset"),false);
  channel.stop();
});
