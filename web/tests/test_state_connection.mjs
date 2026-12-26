import {webTestPython} from "./regression_python.mjs";
import {delimiter} from "node:path";
import assert from "node:assert/strict";
import test from "node:test";
import {registerHooks} from "node:module";
import {spawn} from "node:child_process";
import {once} from "node:events";
import {fileURLToPath} from "node:url";

const hooks=registerHooks({resolve(specifier,context,next) {
  return next(specifier==="./stateProtocol" && context.parentURL?.endsWith("/stateConnection.ts")
    ? specifier+".ts" : specifier,context);
}});
const {StateConnection,stateSocketUrl,STATE_TIMEOUT_MS,INITIAL_WINDOW_MS}=
  await import("../frontend/src/services/stateConnection.ts");
hooks.deregister();

const helloPayload={robot_id:null,boot_id:null,preview_generation:"gen1",registry_revision:3,
  mode:"DEVELOPMENT",hardware_dispatch:false};
const envelope=(type="state.hello",seq=1,payload=helloPayload,stream="s1")=>
  JSON.stringify({version:"1.0",type,payload,stream_id:stream,seq});
const heartbeat=(seq=2,stream="s1")=>envelope("state.heartbeat",seq,{},stream);

function clock() {
  let now=0,id=0;
  const timers=new Map();
  return {now:()=>now,schedule(cb,delay){timers.set(++id,{cb,at:now+delay});return id;},
    cancel(i){timers.delete(i);},count:()=>timers.size,callbacks:()=>[...timers.values()].map(x=>x.cb),
    jump(ms){now+=ms;},
    advance(ms){
      const end=now+ms;
      for (;;) {
        const next=[...timers.entries()].sort((a,b)=>a[1].at-b[1].at)[0];
        if(!next||next[1].at>end)break;
        now=Math.max(now,next[1].at);timers.delete(next[0]);next[1].cb();
      }
      now=end;
    }};
}
class FakeSocket {
  readyState=0; onopen=null; onmessage=null; onerror=null; onclose=null; closeCalls=0; sent=[];
  send(text){this.sent.push(JSON.parse(text));}
  open(){this.readyState=1; this.onopen?.({});}
  message(data){this.onmessage?.({data});}
  error(){this.onerror?.({});}
  close(){this.closeCalls++;this.readyState=2;}
  finish(code=1006){this.readyState=3;this.onclose?.({code});}
}
function setup(extra={}) {
  const time=clock(),sockets=[],states=[],messages=[],attemptTimes=[];
  let failFactory=false;
  const connection=new StateConnection({origin:"https://192.168.178.88:8000",now:time.now,timers:time,
    createSocket(url){
      assert.equal(url,"wss://192.168.178.88:8000/ws/v1/state");
      attemptTimes.push(time.now());
      if(failFactory)throw Error("unavailable");
      const s=new FakeSocket();sockets.push(s);return s;
    },onState:s=>states.push(s),onMessage:m=>messages.push(m),...extra});
  return {time,sockets,states,messages,attemptTimes,connection,failFactory:()=>{failFactory=true;}};
}
function connected(s,stream="s1") {
  s.connection.start();
  const socket=s.sockets.at(-1);
  socket.open();socket.message(envelope("state.hello",1,helloPayload,stream));
  assert.equal(s.connection.snapshot.status,"CONNECTED");
  return socket;
}

test("same-origin WSS and explicit loopback development only",()=>{
  assert.equal(stateSocketUrl("https://192.168.178.88:8000"),"wss://192.168.178.88:8000/ws/v1/state");
  for(const origin of ["http://localhost:8000","http://127.0.0.1:8000","http://[::1]:8000"])
    assert.equal(stateSocketUrl(origin),origin.replace("http:","ws:")+"/ws/v1/state");
  for(const origin of ["http://192.168.178.88:8000","https://robot.local/path","https://robot.local?pin=1",
    "https://x@y","ws://localhost:8000","null"])
    assert.throws(()=>stateSocketUrl(origin));
});

test("open is not Hello, valid Hello is connected not operational",()=>{
  const s=setup();s.connection.start();s.connection.start();
  assert.equal(s.sockets.length,1);assert.equal(s.time.count(),1);
  const socket=s.sockets[0];socket.open();
  assert.equal(s.connection.snapshot.status,"CONNECTING");
  assert.equal(s.connection.markOperational(),false);
  socket.message(envelope());
  assert.equal(s.connection.snapshot.status,"CONNECTED");
  assert.equal(s.connection.snapshot.mode,"INITIAL");
  assert.equal(s.connection.snapshot.hello.hardware_dispatch,false);
  assert.equal(s.connection.snapshot.streamId,"s1");
  assert.equal(s.connection.markOperational(),true);
  assert.equal(s.connection.snapshot.mode,"OPERATIONAL");
  assert.equal(s.messages.length,1);
  s.connection.stop();socket.finish();
  assert.equal(s.time.count(),0);
});

test("valid heartbeat/data renew liveness; three second timeout fences closing socket",()=>{
  const s=setup(),socket=connected(s);
  s.time.advance(2500);socket.message(heartbeat());
  s.time.advance(2500);socket.message(envelope("state.snapshot",3,{}));
  s.time.advance(STATE_TIMEOUT_MS-1);assert.equal(s.connection.snapshot.status,"CONNECTED");
  s.time.advance(1);assert.equal(s.connection.snapshot.failure,"TIMEOUT");
  assert.equal(s.connection.snapshot.hello,null);
  assert.equal(socket.closeCalls,1);
  s.time.advance(2000);assert.equal(s.sockets.length,1);
  socket.finish();s.time.advance(999);assert.equal(s.sockets.length,1);
  s.time.advance(1);assert.equal(s.sockets.length,2);
  s.connection.stop();s.sockets[1].finish();
});

test("late heartbeat after monotonic deadline cannot revive the connection",()=>{
  const s=setup(),socket=connected(s);
  // Simulate browser timer throttling: clock progresses before scheduled callback.
  s.time.jump(3001);socket.message(heartbeat());
  assert.equal(s.connection.snapshot.failure,"TIMEOUT");
  assert.equal(s.messages.length,1);
  s.connection.stop();socket.finish();
});

test("initial retry window halts at 60 seconds; manual retry starts a fresh window",()=>{
  const s=setup();s.failFactory();s.connection.start();
  s.time.advance(10000);assert.deepEqual(s.attemptTimes,Array.from({length:11},(_,i)=>i*1000));
  s.time.advance(49000);assert.equal(s.attemptTimes.at(-1),58000);
  assert.equal(s.connection.snapshot.retryAvailable,false);
  s.time.advance(1000);
  assert.equal(s.connection.snapshot.status,"RETRY_REQUIRED");
  assert.equal(s.connection.snapshot.retryAvailable,true);assert.equal(s.time.count(),0);
  const count=s.attemptTimes.length;
  s.time.advance(200000);s.connection.start();assert.equal(s.attemptTimes.length,count);
  assert.equal(s.connection.retry(),true);
  assert.equal(s.attemptTimes.length,count+1);
  assert.equal(s.connection.snapshot.attempts,1);
  assert.equal(s.connection.snapshot.retryAvailable,false);
  s.connection.stop();
});

test("runtime outage retries indefinitely and manual retry expedites one pending attempt",()=>{
  const s=setup(),socket=connected(s);
  s.connection.markOperational();s.failFactory();socket.finish();
  s.time.advance(60000);
  assert.equal(s.connection.snapshot.mode,"OPERATIONAL");
  assert.equal(s.connection.snapshot.status,"RECONNECTING");
  assert.equal(s.connection.snapshot.retryAvailable,true);
  assert.equal(s.attemptTimes.at(-1),58000);
  const count=s.attemptTimes.length, replay=s.time.callbacks()[0];
  assert.equal(s.connection.retry(),true);
  assert.equal(s.attemptTimes.length,count+1);assert.equal(s.time.count(),1);
  replay();assert.equal(s.attemptTimes.length,count+1);
  s.time.advance(20000);assert.ok(s.attemptTimes.length>count+2);
  assert.equal(s.connection.snapshot.status,"RECONNECTING");
  s.connection.stop();assert.equal(s.time.count(),0);
});

test("missing Hello, browser close fence and exhausted retry eligibility",()=>{
  const s=setup();s.connection.start();const socket=s.sockets[0];socket.open();
  s.time.advance(STATE_TIMEOUT_MS);
  assert.equal(s.connection.snapshot.failure,"TIMEOUT");assert.equal(socket.closeCalls,1);
  s.time.advance(INITIAL_WINDOW_MS-STATE_TIMEOUT_MS);
  assert.equal(s.connection.snapshot.status,"RETRY_REQUIRED");
  assert.equal(s.connection.snapshot.retryAvailable,false);
  assert.equal(s.connection.retry(),false);
  socket.finish();
  assert.equal(s.connection.snapshot.retryAvailable,true);
  assert.equal(s.connection.retry(),true);assert.equal(s.sockets.length,2);
  s.connection.stop();s.sockets[1].finish();
});

test("invalid Hello/heartbeat, binary, duplicate, gap and wrong stream never deliver",()=>{
  for(const [text,reason,first] of [
    [envelope("state.hello",1,{...helloPayload,hardware_dispatch:true}),"INVALID_HELLO",true],
    [envelope("state.hello",1,{...helloPayload,boot_id:"bad"}),"INVALID_HELLO",true],
    [heartbeat(2),"HELLO_REQUIRED",true],
    [envelope("state.hello",2),"HELLO_REQUIRED",true],
    [envelope("state.heartbeat",2,{extra:true}),"INVALID_HEARTBEAT",false],
    [new Uint8Array([0]),"INVALID_MESSAGE",false],
    [heartbeat(1),"SEQUENCE_GAP",false],
    [heartbeat(3),"SEQUENCE_GAP",false],
    [heartbeat(2,"wrong"),"STREAM_MISMATCH",false],
    [envelope(),"UNEXPECTED_HELLO",false]
  ]) {
    const s=setup();let socket;
    if(first){s.connection.start();socket=s.sockets[0];socket.open();}
    else socket=connected(s);
    socket.message(text);
    assert.equal(s.connection.snapshot.failure,reason);
    assert.equal(s.messages.length,first?0:1);
    assert.equal(socket.closeCalls,1);
    s.connection.stop();socket.finish();
  }
});

test("code 1008 not session revocation; error plus close schedules once",()=>{
  const s=setup(),socket=connected(s);s.connection.markOperational();
  socket.error();socket.error();assert.equal(socket.closeCalls,1);
  socket.finish(1008);
  assert.equal(s.connection.snapshot.failure,"SOCKET_ERROR");
  assert.equal(s.connection.snapshot.closeCode,1008);
  assert.equal(s.time.count(),1);
  s.time.advance(1000);assert.equal(s.sockets.length,2);
  const recovered=s.sockets[1];recovered.open();recovered.message(envelope("state.hello",1,helloPayload,"s2"));
  assert.equal(s.connection.snapshot.status,"CONNECTED");
  assert.equal(s.connection.snapshot.mode,"OPERATIONAL");
  assert.equal(s.connection.snapshot.streamId,"s2");
  assert.equal(s.connection.snapshot.failure,null);
  s.connection.stop();recovered.finish();
});

test("stop during connection, close and retry invalidates old callbacks",()=>{
  const s=setup();s.connection.start();const socket=s.sockets[0];
  const oldMessage=socket.onmessage, oldTimer=s.time.callbacks()[0];
  s.connection.stop();s.connection.start(); // no second connection before close
  oldMessage({data:envelope()});oldTimer();
  assert.equal(s.sockets.length,1);assert.equal(s.messages.length,0);
  socket.finish();s.time.advance(1000);
  assert.equal(s.sockets.length,2);
  const s2=s.sockets[1];s2.finish();
  const retryTimer=s.time.callbacks()[0];
  s.connection.stop();retryTimer();s.time.advance(100000);
  assert.equal(s.sockets.length,2);assert.equal(s.time.count(),0);
  assert.equal(s.connection.snapshot.status,"STOPPED");assert.equal(s.connection.snapshot.retryAvailable,false);
});

test("bounded timer/socket count over repeated recovery cycles",()=>{
  const s=setup();let socket=connected(s);s.connection.markOperational();
  for(let i=0;i<100;i++){
    socket.finish();assert.equal(s.time.count(),1);
    s.time.advance(1000);socket=s.sockets.at(-1);socket.open();
    socket.message(envelope("state.hello",1,helloPayload,"s"+(i+2)));
    assert.equal(s.connection.snapshot.status,"CONNECTED");assert.equal(s.time.count(),1);
  }
  s.connection.stop();socket.finish();
  assert.equal(s.time.count(),0);assert.equal(s.connection.snapshot.status,"STOPPED");
});

test("native WebSocket lifecycle against actual loopback Backend",{timeout:15000},async()=>{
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
  let errors="", connection, timer;
  child.stderr.on("data",chunk=>{errors=(errors+chunk).slice(-4096);});
  const exit=once(child,"exit");
  try {
    const port=await Promise.race([
      once(child.stdout,"data").then(([chunk])=>Number(String(chunk).trim())),
      exit.then(([code])=>{throw Error("Backend exited "+code+" "+errors);}),
      new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error("Startup timeout")),5000);})
    ]);
    clearTimeout(timer);assert.ok(Number.isInteger(port)&&port>0);
    const origin="http://127.0.0.1:"+port;
    const messages=[];
    // Node's native WebSocket supports explicit headers; browser sets Origin itself.
    connection=new StateConnection({origin,createSocket:url=>new WebSocket(url,{headers:{Origin:origin}}),
      onMessage:m=>messages.push(m)});
    connection.start();
    const deadline=performance.now()+8000;
    while(!messages.some(m=>m.type==="state.heartbeat")&&performance.now()<deadline)
      await new Promise(resolve=>setTimeout(resolve,25));
    assert.equal(connection.snapshot.status,"CONNECTED",JSON.stringify(connection.snapshot)+" "+errors);
    assert.equal(messages[0].type,"state.hello");assert.equal(messages[1].type,"state.heartbeat");
    assert.equal(connection.snapshot.mode,"INITIAL");
  } finally {
    clearTimeout(timer);connection?.stop();child.kill("SIGTERM");
    let killTimer;try {await Promise.race([exit,new Promise(resolve=>{killTimer=setTimeout(()=>{child.kill("SIGKILL");resolve();},2000);})]);}
    finally {clearTimeout(killTimer);}
  }
});

test("read-only sender requires validated current stream, never dispatches Control",()=>{
  const s=setup();s.connection.start();const socket=s.sockets[0];socket.open();
  const request={type:"state.subscribe",payload:{group:"computing",interval_ms:1000,request_id:"r1"}};
  assert.equal(s.connection.send("s1",request),false);
  socket.message(envelope());assert.equal(s.connection.send("wrong",request),false);
  assert.throws(()=>s.connection.send("s1",{type:"control.request",payload:{}}));
  assert.equal(socket.sent.length,0);
  assert.equal(s.connection.send("s1",request),true);
  assert.deepEqual(socket.sent,[{version:"1.0",type:request.type,payload:request.payload,stream_id:"s1"}]);
  s.connection.stop();assert.equal(s.connection.send("s1",request),false);socket.finish();
});
