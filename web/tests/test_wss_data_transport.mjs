import assert from "node:assert/strict";
import test from "node:test";
import {registerHooks} from "node:module";
import {readFileSync} from "node:fs";
import {spawn} from "node:child_process";
import {once} from "node:events";
import {fileURLToPath} from "node:url";
import {WebStateStore} from "../frontend/src/store/webStateStore.ts";
import {DataSynchronization,parseRegistry} from "../frontend/src/services/dataSynchronization.ts";

const hook=registerHooks({resolve(specifier,context,next){
  return next((context.parentURL?.endsWith("/stateConnection.ts") && specifier==="./stateProtocol") ||
    (context.parentURL?.endsWith("/wssDataTransport.ts") &&
      ["./subscriptionManager","./dataSynchronization"].includes(specifier)) ? specifier+".ts":specifier,context);
}});
const {StateConnection}=await import("../frontend/src/services/stateConnection.ts");
const {decodeRestMessage}=await import("../frontend/src/services/stateProtocol.ts");
const {WssDataTransport}=await import("../frontend/src/services/wssDataTransport.ts");
hook.deregister();

const registry=JSON.parse(readFileSync(new URL("../../contracts/data_registry.json",import.meta.url),"utf8"));
const fixtures=JSON.parse(readFileSync(new URL("../backend/app/config/test_data.json",import.meta.url),"utf8")).values;
const assignments=Object.fromEntries(registry.parameters.map(e=>[e.id,Object.prototype.hasOwnProperty.call(fixtures,e.id)?"TEST":"LIVE"]));
const groups=[
  {id:"computing",mode:"PERIODIC",interval_ms:1000,data_ids:registry.parameters.filter(e=>assignments[e.id]==="LIVE"&&e.id.startsWith("system.")&&!e.id.startsWith("system.storage.")).map(e=>e.id)},
  {id:"network",mode:"PERIODIC",interval_ms:1000,data_ids:["network.interfaces"]},
  {id:"storage",mode:"PERIODIC",interval_ms:5000,data_ids:registry.parameters.filter(e=>e.id.startsWith("system.storage.")).map(e=>e.id)},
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
function setup(options={}){
  const time=clock(),store=new WebStateStore(),data=new DataSynchronization(store,time.now,time),sockets=[];
  let transport,seq=1;
  const connection=new StateConnection({origin:"https://robot.local",now:time.now,timers:time,
    createSocket(){const s=new FakeSocket();sockets.push(s);return s;},
    onState:s=>transport?.onLinkState(s),onMessage:m=>transport?.receive(m)});
  connection.start();const socket=sockets[0];socket.open();socket.message(env("state.hello",hello,seq));
  data.initialize(parseRegistry(raw));
  transport=new WssDataTransport(connection,data,{maxConsumers:8,now:time.now,timers:time,...options});
  const message=(type,payload)=>socket.message(env(type,payload,++seq));
  const ack=(request=socket.sent.at(-1),overrides={})=>{
    const {group,request_id,interval_ms}=request.payload;
    message("state.subscription",{group,request_id,active:request.type==="state.subscribe",
      mode:groups.find(g=>g.id===group).mode,interval_ms:interval_ms??null,...overrides});
  };
  const advance=ms=>{while(ms>=1000){time.advance(1000);message("state.heartbeat",{});ms-=1000;}time.advance(ms);};
  const stop=()=>{transport.stop();connection.stop();data.reset();socket.finish();};
  transport.start();
  return {time,store,data,connection,transport,socket,sockets,message,ack,advance,stop,
    ready(){ack();message("state.snapshot",snapshot("test"));assert.equal(transport.status,"READY");},
    subscribe(group="computing",rate=1000){const handle=transport.acquire(group,"Screen",rate);time.advance(100);ack();return handle;}};
}

test("static ACK is not synchronization; only static Snapshot permits LIVE demand",()=>{
  const s=setup();assert.equal(s.socket.sent.length,1);assert.deepEqual(s.socket.sent[0].payload,{group:"test",interval_ms:null,request_id:"sub-1"});
  assert.equal(s.transport.status,"SYNCING");assert.throws(()=>s.transport.acquire("computing","Screen",1000));
  s.ack();assert.equal(s.transport.status,"SYNCING");assert.equal(s.store.getStats().records,0);
  s.message("state.snapshot",snapshot("test"));assert.equal(s.transport.status,"READY");
  assert.equal(s.store.getStats().records,24);assert.equal(s.store.getData(TEST).source,"TEST");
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
  s.transport.acquire("network","Screen",1);s.time.advance(100);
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

test("actual loopback Backend: versioned Registry, WSS Snapshot/Delta, all 39 IDs",{timeout:20000},async()=>{
  const backend=fileURLToPath(new URL("../backend",import.meta.url));
  const child=spawn(process.env.YORIK_TEST_PYTHON||"python3",["-B","-u","-c",`
import socket, uvicorn
from app.main import app
from app.sessions.bounded_transport import BoundedStateProtocol
sock = socket.socket()
sock.bind(("127.0.0.1",0))
sock.listen(16)
print(sock.getsockname()[1],flush=True)
uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",log_level="error",lifespan="off",
    ws=BoundedStateProtocol,ws_max_size=4096,ws_per_message_deflate=False)).run(sockets=[sock])
`],{env:{...process.env,PYTHONPATH:backend,YORIK_PREVIEW_ORIGIN:""},stdio:["ignore","pipe","pipe"]});
  let error="",connection,transport,timer,data;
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
    await waitFor(()=>transport.status==="READY","static sync");assert.equal(store.getStats().records,24);
    connection.markOperational();
    const handles=data.getGroups().filter(g=>g.mode==="PERIODIC").map(g=>transport.acquire(g.id,"Screen",g.interval_ms));
    await waitFor(()=>store.getStats().records===39&&deltas>0,"all 39 and newer Delta");
    assert.equal(store.getData(TEST).source,"TEST");assert.equal(store.getData(CPU).source,"LIVE");
    assert.equal(transport.getStats().confirmedGroups,4);assert.equal(data.getGroupRequestMs("computing"),null);
    handles.forEach(h=>h.release());
    await waitFor(()=>transport.getStats().confirmedGroups===1&&transport.getStats().pending===0,"unsubscribe ACKs");
  }finally{
    clearTimeout(timer);transport?.stop();connection?.stop();data?.reset();child.kill("SIGTERM");
    let kill;try{await Promise.race([exit,new Promise(r=>{kill=setTimeout(()=>{child.kill("SIGKILL");r();},2000);})]);}finally{clearTimeout(kill);}
  }
});
