import {webTestPython} from "./regression_python.mjs";
import {delimiter} from "node:path";
import assert from "node:assert/strict";
import test from "node:test";
import {registerHooks} from "node:module";
import {readFileSync} from "node:fs";
import {spawn} from "node:child_process";
import {once} from "node:events";
import {fileURLToPath} from "node:url";
import {PreviewSession} from "../frontend/src/services/previewSession.ts";
import {WebStateStore} from "../frontend/src/store/webStateStore.ts";
import {DataSynchronization,parseRegistry,liveGroupsForIds} from "../frontend/src/services/dataSynchronization.ts";

const hook=registerHooks({resolve(specifier,context,next){
  return next((context.parentURL?.endsWith("/stateConnection.ts") && specifier==="./stateProtocol") ||
    (context.parentURL?.endsWith("/wssDataTransport.ts") &&
      ["./subscriptionManager","./dataSynchronization"].includes(specifier)) ||
    (context.parentURL?.endsWith("/wssStateRuntime.ts") &&
      ["./stateConnection","./wssDataTransport","./dataSynchronization","./stateProtocol","./subscriptionManager"].includes(specifier))
    ? specifier+".ts":specifier,context);
}});
const {StateConnection}=await import("../frontend/src/services/stateConnection.ts");
const {decodeRestMessage}=await import("../frontend/src/services/stateProtocol.ts");
const {WssDataTransport}=await import("../frontend/src/services/wssDataTransport.ts");
const {WssStateRuntime}=await import("../frontend/src/services/wssStateRuntime.ts");
hook.deregister();

const registry=JSON.parse(readFileSync(new URL("../../contracts/data_registry.json",import.meta.url),"utf8"));
const fixtures=JSON.parse(readFileSync(new URL("./test_data.json",import.meta.url),"utf8")).values;
const assignments=Object.fromEntries(registry.parameters.map(e=>[e.id,(e.id==="robot.program.status"||e.id.startsWith("camera.")||e.id.startsWith("storage.service.")||e.id==="vision.configuration.capture_preset")?null:Object.prototype.hasOwnProperty.call(fixtures,e.id)?"TEST":"LIVE"]));
const groups=[
  {id:"computing",mode:"PERIODIC",interval_ms:1000,data_ids:registry.parameters.filter(e=>assignments[e.id]==="LIVE"&&e.id.startsWith("system.")&&!e.id.startsWith("system.storage.")&&e.update_policy==="PERIODIC").map(e=>e.id)},
  {id:"identity",mode:"ON_CHANGE",interval_ms:null,data_ids:["system.identity.model","system.memory.total","system.memory.swap.total"]},
  {id:"safety",mode:"ON_CHANGE",interval_ms:null,data_ids:["system.safety.status"]},
  {id:"storage",mode:"PERIODIC",interval_ms:5000,data_ids:["system.storage.free","system.storage.used"]},
  {id:"storage_capacity",mode:"ON_CHANGE",interval_ms:null,data_ids:["system.storage.total"]},
  {id:"network",mode:"ON_CHANGE",interval_ms:null,data_ids:["network.interfaces"]},
  {id:"network_profile",mode:"ON_CHANGE",interval_ms:null,data_ids:["network.profile"]},
  {id:"dji_battery",mode:"PERIODIC",interval_ms:1000,data_ids:["power.battery.dji.soc", "power.battery.dji.voltage", "power.battery.dji.current", "power.battery.dji.temperature", "power.battery.dji.power"]},
  {id:"motion_velocity",mode:"PERIODIC",interval_ms:100,data_ids:["motion.velocity.x.measured", "motion.velocity.y.measured", "motion.yaw_rate.measured", "motion.wheel.fr.rpm.measured", "motion.wheel.fl.rpm.measured", "motion.wheel.rl.rpm.measured", "motion.wheel.rr.rpm.measured", "motion.wheels.esc", "motion.odometry.encoder_pose"]},
  {id:"motion_imu",mode:"PERIODIC",interval_ms:100,data_ids:["motion.dji.imu.acceleration.x", "motion.dji.imu.angular_velocity.x", "motion.dji.imu.acceleration.y", "motion.dji.imu.angular_velocity.y", "motion.dji.imu.acceleration.z", "motion.dji.imu.angular_velocity.z", "motion.dji.attitude.roll", "motion.dji.attitude.pitch", "motion.dji.attitude.yaw"]},
  {id:"motion_diagnostics",mode:"PERIODIC",interval_ms:1000,data_ids:["motion.propulsion.status"]},
  {id:"test",mode:"STATIC",interval_ms:null,data_ids:Object.keys(fixtures)}
];
const raw={preview_generation:"gen1",registry,assignments,groups};
const hello={robot_id:null,boot_id:null,preview_generation:"gen1",registry_revision:registry.registry_revision,mode:"DEVELOPMENT",hardware_dispatch:false};
const CPU="system.cpu.temperature", TEST=Object.keys(fixtures)[0];
const snapshot=(group,seq=1,temp=45)=>({preview_generation:"gen1",registry_revision:registry.registry_revision,group,sample_sequence:seq,
  records:groups.find(g=>g.id===group).data_ids.map(id=>{
    const value=group==="test"?fixtures[id]:id===CPU?temp:null;
    return {id,value,source:assignments[id],validity:value===null?"UNKNOWN":"VALID",
      provenance:group==="test"?"FIXTURE":"REPORTED",producer:group==="test"?"fixture.static":"test.os",
      measurement_time:null,received_time:null,publication_time:null,age_ms:null,received_age_ms:group==="test"?null:0};
  })});
const env=(type,payload,seq,stream="s1")=>JSON.stringify({version:"1.0",type,payload,seq,stream_id:stream});
function clock(){
  let now=0,id=0;const items=new Map();
  return {now:()=>now,schedule(cb,delay){items.set(++id,{cb,at:now+delay});return id;},cancel(i){items.delete(i);},
    count:()=>items.size,callbacks:()=>[...items.values()].map(x=>x.cb),jump(ms){now+=ms;},
    advance(ms){const end=now+ms;for(;;){const next=[...items.entries()].sort((a,b)=>a[1].at-b[1].at)[0];
      if(!next||next[1].at>end)break;now=Math.max(now,next[1].at);items.delete(next[0]);next[1].cb();}now=end;}};
}
class FakeSocket{
  readyState=0;onopen=null;onmessage=null;onerror=null;onclose=null;sent=[];closed=0;
  open(){this.readyState=1;this.onopen?.({});}
  send(text){if(this.readyState!==1)throw Error("not open");this.sent.push(JSON.parse(text));}
  message(text){this.onmessage?.({data:text});}
  close(){this.closed++;this.readyState=2;}
  finish(){this.readyState=3;this.onclose?.({code:1006});}
}
function setup(options={},registryBody=raw){
  const time=clock(),store=new WebStateStore(),data=new DataSynchronization(store,time.now,time),sockets=[];
  let transport,seq=1;
  const connection=new StateConnection({origin:"https://robot.local",now:time.now,timers:time,
    createSocket(){const s=new FakeSocket();sockets.push(s);return s;},
    onState:s=>transport?.onLinkState(s),onMessage:m=>transport?.receive(m)});
  connection.start();const socket=sockets[0];socket.open();socket.message(env("state.hello",hello,seq));
  data.initialize(parseRegistry(registryBody));
  transport=new WssDataTransport(connection,data,{maxConsumers:8,now:time.now,timers:time,...options});
  const message=(type,payload)=>socket.message(env(type,payload,++seq));
  const ack=(request=socket.sent.at(-1),overrides={})=>{
    const {group,request_id,interval_ms}=request.payload;
    message("state.subscription",{group,request_id,active:request.type==="state.subscribe",
      mode:registryBody.groups.find(g=>g.id===group).mode,interval_ms:interval_ms??null,...overrides});
  };
  const advance=ms=>{while(ms>=1000){time.advance(1000);message("state.heartbeat",{});ms-=1000;}time.advance(ms);};
  const stop=()=>{transport.stop();connection.stop();data.reset();socket.finish();};
  transport.start();
  return {time,store,data,connection,transport,socket,sockets,message,ack,advance,stop,
    ready(){ack();message("state.snapshot",snapshot("test"));assert.equal(transport.status,"READY");},
    subscribe(group="computing",rate=groups.find(g=>g.id===group).interval_ms){const handle=transport.acquire(group,"Screen",rate);time.advance(100);ack();return handle;}};
}

test("data ID demand follows authorized Registry groups across independent policies",()=>{
  const mixed=[
    {id:"dynamic",mode:"PERIODIC",interval_ms:1000,data_ids:[CPU,"system.uptime"]},
    {id:"identity",mode:"ON_CHANGE",interval_ms:null,data_ids:["system.identity.model"]},
    {id:"safety",mode:"ON_CHANGE",interval_ms:null,data_ids:["system.safety.status"]},
    {id:"test",mode:"STATIC",interval_ms:null,data_ids:[TEST]}
  ];
  assert.deepEqual(liveGroupsForIds(mixed,[CPU,CPU,"system.identity.model",TEST,"robot.program.status"])
    .map(g=>[g.id,g.interval_ms]),[["dynamic",1000],["identity",null]]);
});
test("partial ON_CHANGE evidence never renews an unchanged receipt or invalid value",()=>{
  const safety="system.safety.status",program="robot.program.status",time=clock();
  const store=new WebStateStore(),data=new DataSynchronization(store,time.now,time);
  // Explicit test-only group with mixed evidence; production Registry is untouched.
  const testRegistry=structuredClone(registry);
  const entry=testRegistry.parameters.find(e=>e.id===safety);
  entry.update_policy="ON_CHANGE";entry.update_interval_ms=null;
  const ids=[safety,program],group={id:"events",mode:"ON_CHANGE",interval_ms:null,data_ids:ids};
  data.initialize(parseRegistry({preview_generation:"g",registry:testRegistry,
    assignments:Object.fromEntries(testRegistry.parameters.map(e=>[e.id,ids.includes(e.id)?"LIVE":null])),groups:[group]}));
  const base={preview_generation:"g",registry_revision:testRegistry.registry_revision,group:"events"};
  const r=id=>({id,value:{current:true},source:"LIVE",validity:"VALID",provenance:"REPORTED",producer:"test",
    measurement_time:null,received_time:"2026-12-26T14:00:00Z",publication_time:"2026-12-26T14:00:00Z",
    age_ms:null,received_age_ms:0});
  data.accept("events",{...base,sample_sequence:1,records:ids.map(r)},null);
  const metadata=(id,changed)=>({id,measurement_time:null,
    received_time:changed?"2026-12-26T14:00:02Z":"2026-12-26T14:00:00Z",
    publication_time:"2026-12-26T14:00:02Z",age_ms:null,received_age_ms:0});
  time.advance(2000);
  data.acceptFreshness("events",{...base,event:"SOURCE_FRESHNESS",sample_sequence:2,
    records:[metadata(safety,false),metadata(program,true)]});
  time.advance(1000);
  assert.equal(store.getData(safety).validity,"STALE");
  assert.equal(store.getData(program).validity,"VALID");
  const unavailable={...r(safety),value:null,validity:"UNKNOWN",received_time:"2026-12-26T14:00:03Z"};
  data.accept("events",{...base,sample_sequence:3,records:[unavailable,{...r(program),received_time:"2026-12-26T14:00:03Z"}]},null);
  const fresh=(id)=>({...metadata(id,true),received_time:"2026-12-26T14:00:04Z"});
  data.acceptFreshness("events",{...base,event:"SOURCE_FRESHNESS",sample_sequence:4,records:ids.map(fresh)});
  assert.equal(store.getData(safety).validity,"UNKNOWN");
  assert.throws(()=>data.acceptFreshness("events",{...base,event:"SOURCE_FRESHNESS",sample_sequence:5,records:ids.map(fresh)}));
  data.markLost("events");
  data.acceptFreshness("events",{...base,event:"SOURCE_FRESHNESS",sample_sequence:5,
    records:[fresh(safety),{...fresh(program),received_time:"2026-12-26T14:00:05Z"}]});
  assert.equal(store.getData(safety).validity,"SIGNAL_LOST");
  assert.equal(store.getData(program).validity,"VALID");
  data.reset();
});

test("Program event group receives state change and independent source evidence, never timed polling",()=>{
  const id="robot.program.status", group={id:"program",mode:"ON_CHANGE",interval_ms:null,data_ids:[id]};
  const s=setup({}, {...raw,assignments:{...assignments,[id]:"LIVE"},groups:[...groups,group]});
  s.ready();
  assert.throws(()=>s.transport.acquire("program","Screen",1000));
  const handle=s.transport.acquire("program","Screen",null); s.time.advance(100);
  assert.equal(s.socket.sent.at(-1).payload.interval_ms,null); s.ack();
  const base={preview_generation:"gen1",registry_revision:registry.registry_revision,group:"program",sample_sequence:1};
  const r={id,value:{mode:"MAN",program:"IDLE"},source:"LIVE",validity:"VALID",provenance:"REPORTED",
    producer:"robot.logic.program",measurement_time:null,received_time:"2026-12-26T14:00:00Z",
    publication_time:"2026-12-26T14:00:00Z",age_ms:null,received_age_ms:0};
  s.message("state.snapshot",{...base,records:[r]});
  const sent=s.socket.sent.length;
  s.advance(2000); assert.equal(s.socket.sent.length,sent);
  const event={...base,event:"SOURCE_FRESHNESS",sample_sequence:2,records:[{id,measurement_time:null,
    received_time:"2026-12-26T14:00:02Z",publication_time:"2026-12-26T14:00:02Z",age_ms:null,received_age_ms:0}]};
  s.message("state.event",event);
  s.advance(2000);assert.equal(s.store.getData(id).validity,"VALID");assert.equal(s.store.getData(id).value.mode,"MAN");
  s.advance(1000);assert.equal(s.store.getData(id).validity,"STALE");
  s.message("state.delta",{...base,sample_sequence:3,records:[{...r,value:{mode:"AUTO",program:"IDLE"},
    received_time:"2026-12-26T14:00:05Z"}]});
  assert.equal(s.store.getData(id).validity,"VALID");assert.equal(s.store.getData(id).value.mode,"AUTO");
  handle.release();s.advance(3000);assert.equal(s.socket.sent.at(-1).type,"state.unsubscribe");s.ack();
  s.stop();
});

test("static ACK is not synchronization; only static Snapshot permits LIVE demand",()=>{
  const s=setup();assert.equal(s.socket.sent.length,1);assert.deepEqual(s.socket.sent[0].payload,{group:"test",interval_ms:null,request_id:"sub-1"});
  assert.equal(s.transport.status,"SYNCING");assert.throws(()=>s.transport.acquire("computing","Screen",1000));
  s.ack();assert.equal(s.transport.status,"SYNCING");assert.equal(s.store.getStats().records,0);
  s.message("state.snapshot",snapshot("test"));assert.equal(s.transport.status,"READY");
  assert.equal(s.store.getStats().records,20);assert.equal(s.store.getData(TEST).source,"TEST");
  s.advance(2000);assert.equal(s.socket.sent.length,1);s.stop();assert.equal(s.time.count(),0);
});
test("coalesce demand changes while awaiting ACK; enforce 100 ms send spacing",()=>{
  const s=setup();s.ready();
  const a=s.transport.acquire("computing","Screen",2000);s.time.advance(99);assert.equal(s.socket.sent.length,1);
  s.time.advance(1);assert.equal(s.socket.sent.length,2);assert.equal(s.socket.sent[1].payload.interval_ms,2000);
  for(let i=0;i<100;i++)a.update(1000+i);
  a.update(1000);assert.equal(s.socket.sent.length,2);s.ack();
  s.time.advance(99);assert.equal(s.socket.sent.length,2);s.time.advance(1);
  assert.equal(s.socket.sent.length,3);assert.equal(s.socket.sent[2].payload.interval_ms,1000);s.ack();
  assert.equal(s.transport.getStats().pending,0);s.stop();
});
test("one ACK across groups, grace release, update and unsubscribe boundary",()=>{
  const s=setup();s.ready();const a=s.transport.acquire("computing","Screen",1000);
  s.transport.acquire("network","Screen",null);s.time.advance(100);
  assert.equal(s.socket.sent.length,2);assert.equal(s.socket.sent[1].payload.group,"computing");
  s.ack();s.message("state.snapshot",snapshot("computing"));s.time.advance(100);
  assert.equal(s.socket.sent.at(-1).payload.group,"network");s.ack();s.message("state.snapshot",snapshot("network"));
  a.release();s.advance(2999);assert.equal(s.socket.sent.length,3);s.time.advance(1);
  assert.equal(s.socket.sent.at(-1).type,"state.unsubscribe");
  // Delivery remains legal until the server confirms the removal.
  s.message("state.delta",snapshot("computing",2,46));assert.equal(s.store.getData(CPU).value,46);
  s.ack();const old=s.store.getData(CPU).value;
  s.message("state.delta",snapshot("computing",3,99));assert.equal(s.transport.status,"FAILED");
  assert.equal(s.store.getData(CPU).value,old);assert.equal(s.socket.closed,1);s.stop();
});
test("group source error latches only affected LIVE group; newer Delta recovers",()=>{
  const s=setup();s.ready();s.subscribe();s.message("state.snapshot",snapshot("computing"));
  s.subscribe("network");s.message("state.snapshot",snapshot("network"));const network=s.store.getData("network.interfaces");
  const fixture=s.store.getData(TEST);
  s.message("state.error",{error:{code:"DATA_UNAVAILABLE",message:"Data unavailable"},group:"computing"});
  assert.equal(s.store.getData(CPU).validity,"SIGNAL_LOST");assert.equal(s.store.getData("network.interfaces"),network);
  s.message("state.delta",snapshot("computing",1,99));assert.equal(s.store.getData(CPU).validity,"SIGNAL_LOST");
  s.message("state.delta",snapshot("computing",2,46));assert.equal(s.store.getData(CPU).validity,"VALID");
  assert.equal(s.store.getData(TEST),fixture);assert.equal(s.store.getData(CPU).value,46);s.stop();
});
test("ACK timeout independent of heartbeat and late ACK cannot resurrect",()=>{
  const s=setup();s.ready();s.transport.acquire("computing","Screen",1000);s.time.advance(100);
  s.advance(2999);assert.equal(s.transport.status,"READY");s.time.advance(1);
  assert.equal(s.transport.failure,"ACK_TIMEOUT");assert.equal(s.socket.closed,1);
  s.ack();assert.equal(s.transport.getStats().confirmedGroups,0);
  s.socket.finish();s.time.advance(1000);assert.equal(s.sockets.length,2);s.stop();
});
test("monotonic ACK deadline rejects delayed timer delivery",()=>{
  const s=setup();s.ready();s.transport.acquire("computing","Screen",1000);s.time.advance(100);
  s.advance(2000);s.time.jump(1000);s.ack();
  assert.equal(s.transport.failure,"ACK_TIMEOUT");s.stop();
});
test("malformed, unsolicited or wrong ACK never changes scope",()=>{
  for(const override of [{request_id:"other"},{group:"network"},{active:false},{mode:"PERIODIC"},{interval_ms:1000}]){
    const s=setup();s.ack(undefined,override);assert.equal(s.transport.failure,"PROTOCOL");
    assert.equal(s.transport.getStats().confirmedGroups,0);assert.equal(s.store.getStats().records,0);s.stop();
  }
  const s=setup();s.ready();s.ack();assert.equal(s.transport.failure,"PROTOCOL");s.stop();
});
test("Delta before first Snapshot or wrong context and invalid records fail closed",()=>{
  for(const [kind,mutate] of [["state.delta",()=>{}],["state.snapshot",p=>p.registry_revision++],
    ["state.snapshot",p=>p.records[0].source="TEST"],["state.snapshot",p=>p.records.pop()]]){
    const s=setup();s.ready();s.subscribe();const p=snapshot("computing");mutate(p);
    s.message(kind,p);assert.equal(s.transport.failure,"PROTOCOL");assert.equal(s.store.getData(CPU),null);s.stop();
  }
});
test("static source error and missing Snapshot do not establish readiness",()=>{
  let s=setup();s.ack();s.message("state.error",{error:{code:"DATA_UNAVAILABLE",message:"Data unavailable"},group:"test"});
  assert.equal(s.transport.failure,"SOURCE");s.stop();
  s=setup();s.ack();s.advance(4999);assert.equal(s.transport.status,"SYNCING");
  s.time.advance(1);assert.equal(s.transport.failure,"STATIC_TIMEOUT");s.stop();
});
test("status callback acquisition does not send duplicate requests; obsolete timers retire",()=>{
  let transport;
  const s=setup({onStatus(status){if(status==="READY")transport.acquire("computing","Screen",1000);}});
  transport=s.transport;s.ready();s.time.advance(100);
  assert.equal(s.socket.sent.length,2);assert.equal(s.transport.getStats().pending,1);
  const oldCallbacks=s.time.callbacks();s.stop();for(const cb of oldCallbacks)cb();
  assert.equal(s.time.count(),0);assert.equal(s.socket.sent.length,2);
});
test("same-sample reactivation cannot recover lost or stale data; first Snapshot still required",()=>{
  const s=setup();s.ready();const handle=s.subscribe();s.message("state.snapshot",snapshot("computing",5));
  handle.release();s.advance(3000);assert.equal(s.socket.sent.at(-1).type,"state.unsubscribe");s.ack();
  assert.equal(s.store.getData(CPU).validity,"STALE");
  s.transport.acquire("computing","Screen",1000);s.time.advance(100);s.ack();
  s.message("state.snapshot",snapshot("computing",5,99));assert.equal(s.store.getData(CPU).validity,"STALE");
  s.message("state.delta",snapshot("computing",6,46));assert.equal(s.store.getData(CPU).validity,"VALID");s.stop();
});
test("old adapter has no authority over a reset data context or replacement stream",()=>{
  const s=setup();s.ready();s.subscribe();s.message("state.snapshot",snapshot("computing"));
  s.socket.finish();assert.equal(s.transport.failure,"LINK_LOST");assert.equal(s.store.getData(CPU).validity,"SIGNAL_LOST");
  s.data.reset();s.data.initialize(parseRegistry(raw));s.data.accept("computing",snapshot("computing",2),null);
  s.time.advance(1000);const replacement=s.sockets[1];replacement.open();replacement.message(env("state.hello",hello,1,"s2"));
  assert.equal(s.connection.send("s1",{type:"state.subscribe",payload:{group:"computing",interval_ms:1000}}),false);
  assert.equal(s.connection.reconnect("s1"),false);
  s.transport.stop();assert.equal(s.store.getData(CPU).validity,"VALID");assert.equal(replacement.closed,0);
  s.connection.stop();replacement.finish();s.data.reset();
});

test("correlated rejection and socket send failure cannot leave a pending subscription",()=>{
  let s=setup();s.ready();s.transport.acquire("computing","Screen",1000);s.time.advance(100);
  s.message("state.error",{error:{code:"RATE_LIMITED",message:"Rate limit exceeded",request_id:s.socket.sent.at(-1).payload.request_id}});
  assert.equal(s.transport.failure,"PROTOCOL");assert.equal(s.transport.getStats().pending,0);s.stop();
  s=setup();s.ready();s.socket.send=()=>{throw Error("send failure");};
  s.transport.acquire("computing","Screen",1000);s.time.advance(100);
  assert.equal(s.transport.status,"FAILED");assert.equal(s.transport.getStats().pending,0);
  assert.equal(s.connection.snapshot.failure,"SOCKET_ERROR");assert.equal(s.socket.closed,1);s.stop();
});

test("actual loopback Backend: versioned Registry, WSS Snapshot/Delta, 50 registered LIVE IDs",{timeout:35000},async()=>{
  const backend=fileURLToPath(new URL("../backend",import.meta.url));
  const child=spawn(webTestPython(),["-B","-u","-c",`
import socket, uvicorn
from app.main import app
from unittest.mock import patch
from sdh_fixture import FixtureSdh
patch("app.gateways.sdh_consumer.configured_consumer", side_effect=lambda *_: FixtureSdh()).start()
from app.sessions.bounded_transport import BoundedStateProtocol
sock = socket.socket()
sock.bind(("127.0.0.1",0))
sock.listen(16)
print(sock.getsockname()[1],flush=True)
uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",log_level="error",lifespan="off",
    ws=BoundedStateProtocol,ws_max_size=4096,ws_per_message_deflate=False)).run(sockets=[sock])
`],{env:{...process.env,PYTHONPATH:[backend,fileURLToPath(new URL(".",import.meta.url))].join(delimiter),YORIK_PREVIEW_ORIGIN:""},stdio:["ignore","pipe","pipe"]});
  let error="",connection,transport,timer,data,runtime,sessionOwner;
  child.stderr.on("data",chunk=>{error=(error+chunk).slice(-4096);});const exit=once(child,"exit");
  const waitFor=async(predicate,label)=>{const end=performance.now()+8000;
    while(!predicate()&&performance.now()<end)await new Promise(r=>setTimeout(r,25));
    assert.ok(predicate(),label+" "+error+" "+transport?.failure);};
  try{
    const port=await Promise.race([once(child.stdout,"data").then(([chunk])=>Number(String(chunk).trim())),
      exit.then(([code])=>{throw Error("Backend exited "+code+" "+error);}),
      new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error("Startup timeout")),5000);})]);
    clearTimeout(timer);assert.ok(Number.isInteger(port)&&port>0);const origin="http://127.0.0.1:"+port;
    const store=new WebStateStore(),timers={schedule:(cb,ms)=>setTimeout(cb,ms),cancel:t=>clearTimeout(t)};
    data=new DataSynchronization(store,()=>performance.now(),timers);
    let deltas=0;
    connection=new StateConnection({origin,createSocket:url=>new WebSocket(url,{headers:{Origin:origin}}),
      onState:s=>transport?.onLinkState(s),onMessage:m=>{if(m.type==="state.delta")deltas++;transport?.receive(m);}});
    connection.start();await waitFor(()=>connection.snapshot.status==="CONNECTED","Hello");
    const result=await fetch(origin+"/api/v1/registry");assert.equal(result.status,200);
    data.initialize(parseRegistry(decodeRestMessage(await result.text(),"rest.registry").payload));
    transport=new WssDataTransport(connection,data,{maxConsumers:8});transport.start();
    await waitFor(()=>transport.status==="READY","static sync");assert.equal(store.getStats().records,0);
    connection.markOperational();
    const handles=data.getGroups().filter(g=>g.mode!=="STATIC").map(g=>transport.acquire(g.id,"Screen",g.interval_ms));
    await waitFor(()=>store.getStats().records===50&&deltas>0,"50 registered LIVE and newer Delta");
    assert.equal(store.getData(TEST),null);assert.equal(store.getData(CPU).source,"LIVE");
    assert.equal(transport.getStats().confirmedGroups,16);assert.equal(data.getGroupRequestMs("computing"),null);
    await new Promise(r=>setTimeout(r,110));
    assert.equal(transport.requestResync(),true);
    await waitFor(()=>transport.getStats().resyncPending===0&&transport.status==="READY","correlated Resync");
    handles.forEach(h=>h.release());
    await waitFor(()=>transport.getStats().confirmedGroups===0&&transport.getStats().pending===0,"unsubscribe ACKs");
    transport.stop();connection.stop();data.reset();
    const runtimeStore=new WebStateStore(),nativeSockets=[],requests=[];
    const nativeFetch=(path,init)=>{requests.push(path);return fetch(origin+path,init);};
    runtime=new WssStateRuntime(runtimeStore,{origin,maxConsumers:8,fetch:nativeFetch,
      onStatus:status=>sessionOwner.onRuntimeStatus(status),
      createSocket:url=>{const ws=new WebSocket(url,{headers:{Origin:origin}});nativeSockets.push(ws);return ws;}});
    sessionOwner=new PreviewSession(runtime,{fetch:nativeFetch});
    sessionOwner.start();assert.equal(sessionOwner.snapshot.workAllowed,false);
    await waitFor(()=>sessionOwner.snapshot.workAllowed,"session + runtime ready");
    assert.equal(sessionOwner.snapshot.state,"LOCAL_PREVIEW");
    assert.equal(runtimeStore.getStats().records,50);
    assert.equal(runtime.getStats().subscriptions.consumers,0);
    const runtimeHandles=[...groups.filter(g=>g.mode!=="STATIC"),{id:"program",interval_ms:null}].map(g=>runtime.acquire(g.id,"Screen",g.interval_ms));
    await waitFor(()=>runtimeStore.getStats().records===50,"runtime 50 registered LIVE IDs");
    assert.equal(runtimeStore.getData(TEST),null);assert.equal(runtimeStore.getData(CPU).source,"LIVE");
    assert.equal(sessionOwner.checkNow(),true);assert.equal(sessionOwner.snapshot.workAllowed,false);
    await waitFor(()=>sessionOwner.snapshot.workAllowed,"fresh return confirmation");
    const first=runtime.link.streamId,version=runtime.revision;
    nativeSockets.at(-1).close();
    await waitFor(()=>!sessionOwner.snapshot.workAllowed,"session retained, work blocked");
    assert.equal(sessionOwner.snapshot.confirmedAccess,true);
    await waitFor(()=>sessionOwner.snapshot.workAllowed&&runtime.link.streamId!==first,"session + runtime reconnected");
    assert.equal(runtime.revision,version);assert.equal(runtime.getStats().subscriptions.consumers,12);
    assert.equal(runtime.getGroupRequestMs("computing"),null);
    assert.ok(requests.includes("/api/v1/development/session"));assert.ok(requests.includes("/api/v1/registry"));
    assert.ok(requests.every(path=>["/api/v1/development/session","/api/v1/registry"].includes(path)));
    runtimeHandles[0].update(2000);runtimeHandles.forEach(h=>h.release());sessionOwner.stop();
    assert.equal(runtimeStore.getStats().records,0);assert.equal(sessionOwner.snapshot.workAllowed,false);
  }finally{
    clearTimeout(timer);sessionOwner?.stop();runtime?.stop();transport?.stop();connection?.stop();data?.reset();child.kill("SIGTERM");
    let kill;try{await Promise.race([exit,new Promise(r=>{kill=setTimeout(()=>{child.kill("SIGKILL");r();},2000);})]);}finally{clearTimeout(kill);}
  }
});

test("Resync tracks active groups; equal sample cannot refresh; new groups excluded",()=>{
  const s=setup();s.ready();s.subscribe();s.message("state.snapshot",snapshot("computing",2));
  s.time.advance(100);assert.equal(s.transport.requestResync(),true);const id=s.socket.sent.at(-1).payload.request_id;
  assert.equal(s.transport.getStats().resyncPending,2);assert.equal(s.transport.requestResync(),false);
  const old=s.store.getData(CPU);
  s.message("state.snapshot",{...snapshot("test"),request_id:id});s.subscribe("network");
  s.message("state.snapshot",snapshot("network"));assert.equal(s.transport.getStats().resyncPending,1);
  s.message("state.snapshot",{...snapshot("computing",2,99),request_id:id});
  assert.equal(s.transport.getStats().resyncPending,0);assert.equal(s.store.getData(CPU),old);
  assert.equal(s.transport.requestResync(),false);s.advance(1000);assert.equal(s.transport.requestResync(),true);s.stop();
});
test("Resync unsubscribe ACK cancels expected response; group error latches locally",()=>{
  const s=setup();s.ready();const a=s.subscribe();s.message("state.snapshot",snapshot("computing"));
  s.subscribe("network");s.message("state.snapshot",snapshot("network"));s.time.advance(100);
  assert.equal(s.transport.requestResync(),true);const id=s.socket.sent.at(-1).payload.request_id;
  a.release();s.advance(3000);assert.equal(s.socket.sent.at(-1).type,"state.unsubscribe");s.ack();
  assert.equal(s.transport.getStats().resyncPending,2);
  s.message("state.snapshot",{...snapshot("test"),request_id:id});
  s.message("state.error",{group:"network",error:{code:"DATA_UNAVAILABLE",message:"Data unavailable",request_id:id}});
  assert.equal(s.transport.getStats().resyncPending,0);assert.equal(s.transport.status,"READY");
  assert.equal(s.store.getData("network.interfaces").validity,"SIGNAL_LOST");s.stop();
});
test("Resync rejects mismatched correlation, lower and invalid equal sample",()=>{
  for(const kind of ["wrong","lower","invalid"]){
    const s=setup();s.ready();s.subscribe();s.message("state.snapshot",snapshot("computing",2));s.time.advance(100);
    assert.equal(s.transport.requestResync(),true);const id=s.socket.sent.at(-1).payload.request_id;
    const p={...snapshot("computing",kind==="lower"?1:2),request_id:kind==="wrong"?"bad":id};
    if(kind==="invalid")p.records[0].value="bad";
    s.message("state.snapshot",p);assert.equal(s.transport.failure,"PROTOCOL");s.stop();
  }
});
test("Resync absolute 15 second timeout independent of heartbeat",()=>{
  const s=setup();s.ready();s.time.advance(100);
  assert.equal(s.transport.requestResync(),true);s.advance(14999);
  assert.equal(s.transport.status,"READY");s.time.advance(1);
  assert.equal(s.transport.failure,"RESYNC_TIMEOUT");s.stop();
});

const tick=()=>new Promise(r=>setImmediate(r));
function runtimeSetup(){
  const time=clock(),store=new WebStateStore(),sockets=[],requests=[],states=[],seqs=new Map();
  const state={raw,handler:null};
  const runtime=new WssStateRuntime(store,{origin:"https://robot.local",maxConsumers:8,now:time.now,timers:time,
    createSocket(){const s=new FakeSocket();sockets.push(s);return s;},
    onStatus:status=>states.push(status),
    fetch:async(path,init)=>{
      requests.push({path,init});
      if(state.handler)return state.handler(path,init);
      return {status:200,ok:true,text:async()=>JSON.stringify({version:"1.0",type:"rest.registry",payload:state.raw})};
    }});
  function message(type,payload,socket=sockets.at(-1)){
    const cursor=seqs.get(socket);socket.message(env(type,payload,++cursor.seq,cursor.stream));
  }
  async function connect(identity=hello){
    const socket=sockets.at(-1);socket.open();
    seqs.set(socket,{seq:0,stream:"s"+sockets.length});message("state.hello",identity,socket);await tick();return socket;
  }
  function ack(socket=sockets.at(-1)){
    const req=socket.sent.at(-1),{group,request_id,interval_ms}=req.payload;
    message("state.subscription",{group,request_id,active:req.type==="state.subscribe",
      mode:groups.find(g=>g.id===group).mode,interval_ms:interval_ms??null},socket);
  }
  function sample(group,seq=1,generation="gen1",temp=45,type="state.snapshot",revision=registry.registry_revision){
    message(type,{...snapshot(group,seq,temp),preview_generation:generation,registry_revision:revision});
  }
  function stop(){runtime.stop();for(const socket of sockets)if(socket.readyState!==3)socket.finish();}
  function baseline(identity=hello,seq=1){
    ack();sample("test",1,identity.preview_generation,45,"state.snapshot",identity.registry_revision);
    assert.equal(runtime.status,"SYNCING");
    for(const group of groups.filter(g=>g.mode!=="STATIC")){
      time.advance(100);
      assert.equal(sockets.at(-1).sent.at(-1).payload.group,group.id);
      ack();sample(group.id,group.id==="computing"?seq:1,identity.preview_generation,45,"state.snapshot",identity.registry_revision);
    }
    assert.equal(runtime.status,"READY");
  }
  function releaseBootstrap(retained=[]){
    for(const group of groups.filter(g=>g.mode!=="STATIC"&&!retained.includes(g.id))){
      time.advance(100);
      const req=sockets.at(-1).sent.at(-1);
      assert.equal(req.type,"state.unsubscribe");assert.equal(req.payload.group,group.id);ack();
    }
  }
  async function ready(){runtime.start();await connect();baseline();releaseBootstrap();}
  return {runtime,time,store,sockets,requests,states,state,connect,message,ack,sample,stop,ready,baseline,releaseBootstrap};
}

test("Runtime acquires exactly one consumer per authorized group for a selected Data ID set",async()=>{
  const s=runtimeSetup();await s.ready();
  const handles=s.runtime.acquireIds([CPU,"system.uptime","system.storage.total",CPU,TEST,"robot.program.status"],"Screen");
  assert.equal(handles.length,2);
  assert.equal(s.runtime.getStats().subscriptions.consumers,2);
  const socket=s.sockets.at(-1);
  s.time.advance(100);assert.equal(socket.sent.at(-1).payload.group,"computing");s.ack();
  s.time.advance(100);assert.equal(socket.sent.at(-1).payload.group,"storage_capacity");s.ack();
  handles.forEach(h=>h.release());
  assert.equal(s.runtime.getStats().subscriptions.consumers,0);
  s.stop();
});

test("Runtime same identity reconnect retains one manager and handles, no redundant Resync",async()=>{
  const s=runtimeSetup();await s.ready();const handle=s.runtime.acquire("computing","Screen",1000);
  s.time.advance(100);s.ack();s.sample("computing",2);const fixture=s.store.getData(TEST),old=s.sockets[0];
  const version=s.runtime.revision;old.finish();assert.equal(s.runtime.status,"RECOVERING");
  assert.equal(s.store.getData(CPU).validity,"SIGNAL_LOST");handle.update(2000);
  assert.equal(s.runtime.getStats().subscriptions.consumers,1);s.time.advance(1000);const next=await s.connect();
  s.baseline(hello,2);
  assert.equal(next.sent.find(r=>r.type==="state.subscribe"&&r.payload.group==="computing").payload.interval_ms,2000);
  s.releaseBootstrap(["computing"]);
  assert.equal(s.runtime.status,"READY");assert.equal(s.runtime.revision,version);
  assert.equal(s.store.getData(TEST),fixture);assert.equal(s.store.getData(CPU).validity,"SIGNAL_LOST");
  assert.equal(next.sent.filter(r=>r.type==="state.resync").length,0);
  s.sample("computing",3,"gen1",46,"state.delta");assert.equal(s.store.getData(CPU).validity,"VALID");
  handle.update(1000);assert.equal(s.runtime.getStats().subscriptions.consumers,1);s.stop();assert.equal(s.time.count(),0);
});
test("Runtime boot/generation/revision changes clear context and invalidate old handles",async()=>{
  for(const which of ["boot","generation","revision"]){
    const s=runtimeSetup();await s.ready();const handle=s.runtime.acquire("computing","Screen",1000);
    s.time.advance(100);s.ack();s.sample("computing",2);
    s.sockets[0].finish();s.time.advance(1000);const changed={...hello},newRaw=structuredClone(raw);
    if(which==="boot")changed.boot_id="59bce686-3eaa-49e4-bee6-cd7acfb93771";
    if(which==="generation")changed.preview_generation=newRaw.preview_generation="gen2";
    if(which==="revision")changed.registry_revision=++newRaw.registry.registry_revision;
    s.state.raw=newRaw;await s.connect(changed);
    assert.equal(s.store.getData(CPU),null);assert.throws(()=>handle.update(1000));
    assert.throws(()=>s.runtime.acquire("computing","Screen",1000));
    s.baseline(changed);s.releaseBootstrap();
    assert.equal(s.runtime.status,"READY");assert.equal(s.runtime.getStats().subscriptions.consumers,0);s.stop();
  }
});
test("Runtime confirmed Registry authorization loss purges context and never retries",async()=>{
  const s=runtimeSetup();await s.ready();const handle=s.runtime.acquire("computing","Screen",1000);
  s.time.advance(100);s.ack();s.sample("computing",2);s.sockets[0].finish();s.time.advance(1000);
  s.state.handler=async()=>({status:403,ok:false});await s.connect();
  assert.equal(s.runtime.status,"AUTH_REQUIRED");assert.equal(s.store.getRegistry(),null);
  assert.throws(()=>handle.update(1000));s.time.advance(60000);assert.equal(s.sockets.length,2);
  assert.equal(s.runtime.retryAvailable,false);s.stop();
});
test("Runtime sync failure one automatic retry then manual fresh cycle",async()=>{
  const s=runtimeSetup();s.state.handler=async()=>({status:503,ok:false});s.runtime.start();let socket=await s.connect();
  assert.equal(s.runtime.failure,"REGISTRY");assert.equal(s.runtime.retryAvailable,false);
  socket.finish();s.time.advance(1999);assert.equal(s.sockets.length,1);s.time.advance(1);
  socket=await s.connect();assert.equal(s.runtime.status,"RETRY_REQUIRED");assert.equal(s.runtime.retryAvailable,true);
  socket.finish();s.time.advance(60000);assert.equal(s.sockets.length,2);
  s.state.handler=null;assert.equal(s.runtime.retry(),true);await s.connect();s.baseline();s.releaseBootstrap();
  assert.equal(s.runtime.status,"READY");s.stop();assert.equal(s.time.count(),0);
});
test("Runtime late Registry result after stop or timeout is fenced",async()=>{
  for(const timeout of [false,true]){
    const s=runtimeSetup();let resolve;s.state.handler=()=>new Promise(r=>{resolve=r;});
    s.runtime.start();await s.connect();
    if(timeout){s.time.advance(2500);assert.equal(s.runtime.failure,"REGISTRY");}else s.runtime.stop();
    resolve({status:200,ok:true,text:async()=>JSON.stringify({version:"1.0",type:"rest.registry",payload:raw})});
    await tick();assert.equal(s.store.getRegistry(),null);assert.equal(s.sockets[0].sent.length,0);s.stop();
  }
});
test("Runtime metadata change at same identity and Registry/Hello mismatch fail closed",async()=>{
  let s=runtimeSetup();await s.ready();s.sockets[0].finish();s.time.advance(1000);
  const modified=structuredClone(raw);modified.registry.parameters[0].unit="different";
  s.state.raw=modified;await s.connect();assert.equal(s.runtime.failure,"CONTEXT");
  assert.deepEqual(s.store.getRegistry().registry,registry);s.sockets.at(-1).finish();s.time.advance(2000);
  await s.connect();assert.equal(s.runtime.status,"RETRY_REQUIRED");assert.deepEqual(s.store.getRegistry().registry,registry);s.stop();
  s=runtimeSetup();s.runtime.start();s.state.raw={...raw,preview_generation:"wrong"};
  await s.connect();assert.equal(s.runtime.failure,"CONTEXT");assert.equal(s.store.getRegistry(),null);s.stop();
});

test("initial all-group baseline is Registry-driven, waits for snapshot/error and releases only temporary demand",()=>{
  const s=setup({initialLiveSnapshot:true});s.ack();s.message("state.snapshot",snapshot("test"));
  assert.equal(s.transport.status,"SYNCING");
  for(const g of groups.filter(g=>g.mode!=="STATIC")){
    s.time.advance(100);assert.equal(s.socket.sent.at(-1).payload.group,g.id);s.ack();
    assert.equal(s.transport.status,"SYNCING");
    if(g.id==="network")s.message("state.error",{group:g.id,error:{code:"DATA_UNAVAILABLE",message:"Data unavailable"}});
    else s.message("state.snapshot",snapshot(g.id));
  }
  assert.equal(s.transport.status,"READY");
  const h=s.transport.acquire("storage","Screen",5000); // keep existing subscription
  for(const g of groups.filter(g=>g.mode!=="STATIC"&&g.id!=="storage")){
    s.time.advance(100);const req=s.socket.sent.at(-1);
    assert.equal(req.type,"state.unsubscribe");assert.equal(req.payload.group,g.id);s.ack();
  }
  assert.equal(s.transport.getStats().confirmedGroups,2);assert.equal(s.transport.getStats().consumers,1);
  assert.equal(s.socket.sent.filter(m=>m.type==="state.subscribe"&&m.payload.group==="storage").length,1);
  h.release();s.advance(3000);assert.equal(s.socket.sent.at(-1).type,"state.unsubscribe");s.ack();
  assert.equal(s.transport.getStats().confirmedGroups,1);s.stop();assert.equal(s.time.count(),0);
});
