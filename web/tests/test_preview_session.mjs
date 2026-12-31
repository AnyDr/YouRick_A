import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { PreviewSession } from "../frontend/src/services/previewSession.ts";

const tick=()=>new Promise(r=>setImmediate(r));
const reply=(state,ok=true,extra={})=>({ok,json:async()=>({state,hardware_dispatch:false,...(state==="AUTHENTICATED"?{role:"INSPECTOR"}:{}),...extra})});
function clock(){
  let now=0,id=0;const items=new Map();
  return {now:()=>now,schedule(cb,delay){items.set(++id,{cb,at:now+delay});return id;},cancel(i){items.delete(i);},
    count:()=>items.size,callbacks:()=>[...items.values()].map(x=>x.cb),
    async advance(ms){const end=now+ms;for(;;){const next=[...items.entries()].sort((a,b)=>a[1].at-b[1].at)[0];
      if(!next||next[1].at>end)break;now=next[1].at;items.delete(next[0]);next[1].cb();await tick();}now=end;await tick();}};
}
function setup(handler=()=>reply("AUTHENTICATED")){
  const time=clock(),calls=[],states=[];
  const runtime={status:"STOPPED",retryAvailable:false,starts:0,stops:0,retries:0,
    start(){this.starts++;this.status="CONNECTING";session.onRuntimeStatus(this.status);},
    stop(){this.stops++;this.status="STOPPED";session.onRuntimeStatus(this.status);},
    retry(){this.retries++;this.retryAvailable=false;return true;}};
  const state={handler};
  const session=new PreviewSession(runtime,{now:time.now,timers:time,onState:s=>states.push(s),fetch:async(path,init)=>{
    calls.push({path,init,at:time.now()});return state.handler(path,init);
  }});
  return {time,calls,states,runtime,state,session,async start(){session.start();await tick();},
    ready(){runtime.status="READY";session.onRuntimeStatus("READY");},
    recover(){runtime.status="RECOVERING";session.onRuntimeStatus("RECOVERING");},
    reject(){runtime.status="AUTH_REQUIRED";session.onRuntimeStatus("AUTH_REQUIRED");},
    stop(){session.stop();}};
}

test("initial HTTPS checks stop at 60 seconds; manual retry starts a fresh window",async()=>{
  const s=setup(()=>{throw Error("offline");});await s.start();
  await s.time.advance(10000);assert.deepEqual(s.calls.map(c=>c.at),Array.from({length:11},(_,i)=>i*1000));
  await s.time.advance(50000);assert.equal(s.calls.at(-1).at,58000);
  assert.equal(s.session.snapshot.initialExhausted,true);assert.equal(s.session.snapshot.retryAvailable,true);
  assert.equal(s.runtime.starts,0);assert.equal(s.time.count(),0);
  const count=s.calls.length;await s.time.advance(60000);assert.equal(s.calls.length,count);
  assert.equal(s.session.retry(),true);await tick();assert.equal(s.calls.length,count+1);
  assert.equal(s.session.snapshot.retryAvailable,false);s.stop();
});
test("healthy authenticated WSS has no HTTP session polling for all roles",async()=>{
  for(const role of ["INSPECTOR","OBSERVER","DEVELOPER"]){
    const s=setup(()=>reply("AUTHENTICATED",true,{role}));await s.start();s.ready();
    const count=s.calls.length;
    await s.time.advance(3600000);
    assert.equal(s.calls.length,count);assert.equal(s.time.count(),0);
    assert.equal(s.session.snapshot.role,role);assert.equal(s.session.snapshot.workAllowed,true);
    assert.equal(s.session.checkNow(),true);await tick();
    assert.equal(s.calls.length,count+1);assert.equal(s.time.count(),0);
    s.stop();
  }
});

test("fast reconnect requires one fresh HTTP role confirmation before work",async()=>{
  const s=setup();await s.start();s.ready();
  s.recover();s.ready();
  assert.equal(s.session.snapshot.workAllowed,false);
  let resolve;s.state.handler=()=>new Promise(r=>{resolve=r;});
  await s.time.advance(0);
  assert.equal(s.calls.length,2);
  assert.equal(s.session.snapshot.workAllowed,false);
  resolve(reply("AUTHENTICATED"));await tick();
  assert.equal(s.session.snapshot.workAllowed,true);
  await s.time.advance(60000);assert.equal(s.calls.length,2);s.stop();
});

test("a check begun before reconnect cannot authorize the replacement stream",async()=>{
  const s=setup();await s.start();s.ready();
  let resolve;s.state.handler=()=>new Promise(r=>{resolve=r;});s.recover();
  await s.time.advance(2000);assert.equal(s.calls.length,2);
  s.ready();assert.equal(s.session.snapshot.workAllowed,false);
  s.state.handler=()=>reply("AUTHENTICATED",true,{role:"DEVELOPER"});
  resolve(reply("AUTHENTICATED"));await tick();
  assert.equal(s.session.snapshot.workAllowed,false);
  await s.time.advance(0);
  assert.equal(s.calls.length,3);assert.equal(s.session.snapshot.role,"DEVELOPER");
  assert.equal(s.runtime.stops,1);assert.equal(s.runtime.starts,2);
  assert.equal(s.session.snapshot.workAllowed,false);
  s.ready();assert.equal(s.session.snapshot.workAllowed,true);
  await s.time.advance(60000);assert.equal(s.calls.length,3);s.stop();
});

test("fast reconnect with revoked session cannot resume work",async()=>{
  const s=setup();await s.start();s.ready();
  s.state.handler=()=>reply("AUTH_REQUIRED");s.recover();s.ready();
  assert.equal(s.session.snapshot.workAllowed,false);
  await s.time.advance(0);
  assert.equal(s.session.snapshot.state,"AUTH_REQUIRED");
  assert.equal(s.session.snapshot.confirmedAccess,false);assert.equal(s.runtime.stops,1);s.stop();
});

test("confirmed access alone is not synchronized; operational failure preserves existing WSS context",async()=>{
  const s=setup();await s.start();assert.equal(s.session.snapshot.confirmedAccess,true);
  assert.equal(s.session.snapshot.workAllowed,false);assert.equal(s.runtime.starts,1);
  s.ready();assert.equal(s.session.snapshot.workAllowed,true);
  s.state.handler=()=>{throw Error("offline");};s.recover();await s.time.advance(65000);
  assert.equal(s.session.snapshot.state,"UNAVAILABLE");assert.equal(s.session.snapshot.confirmedAccess,true);
  assert.equal(s.session.snapshot.workAllowed,false);assert.equal(s.runtime.stops,0);assert.equal(s.runtime.starts,1);
  assert.equal(s.session.snapshot.initialExhausted,false);
  s.state.handler=()=>reply("AUTHENTICATED");await s.time.advance(2000);
  assert.equal(s.session.snapshot.workAllowed,false);
  s.ready();await s.time.advance(0);
  assert.equal(s.session.snapshot.workAllowed,true);assert.equal(s.runtime.starts,1);s.stop();
});
test("confirmed AUTH_REQUIRED revokes data immediately; login uses existing API only",async()=>{
  const s=setup();await s.start();s.ready();
  s.state.handler=path=>path.endsWith("/login")?reply("AUTHENTICATED"):reply("AUTH_REQUIRED");
  s.recover();await s.time.advance(2000);assert.equal(s.session.snapshot.confirmedAccess,false);
  assert.equal(s.session.snapshot.state,"AUTH_REQUIRED");assert.equal(s.runtime.stops,1);
  assert.equal(s.session.login("test-pin"),true);await tick();
  const login=s.calls.at(-1);assert.equal(login.path,"/api/v1/development/session/login");
  assert.equal(login.init.method,"POST");assert.equal(JSON.parse(login.init.body).pin,"test-pin");
  assert.equal(s.runtime.starts,2);assert.equal(s.session.snapshot.workAllowed,false);s.stop();
});
test("uncertain logout locks access even if later session check is authenticated",async()=>{
  const s=setup();await s.start();s.ready();
  s.state.handler=path=>{if(path.endsWith("/logout"))throw Error("unconfirmed");return reply("AUTHENTICATED");};
  assert.equal(s.session.logout(),true);assert.equal(s.session.snapshot.workAllowed,false);assert.equal(s.runtime.stops,1);
  await tick();await s.time.advance(8000);
  assert.equal(s.session.snapshot.logoutRequested,true);assert.equal(s.session.snapshot.confirmedAccess,false);
  assert.equal(s.runtime.starts,1);assert.equal(s.session.retry(),false);
  s.state.handler=()=>reply("AUTH_REQUIRED");await s.time.advance(2000);
  assert.equal(s.session.snapshot.logoutRequested,false);assert.equal(s.session.snapshot.state,"AUTH_REQUIRED");s.stop();
});
test("Registry auth rejection cannot produce auto-start loop; explicit retry rechecks session",async()=>{
  const s=setup();await s.start();s.ready();s.reject();
  assert.equal(s.session.snapshot.confirmedAccess,false);assert.equal(s.session.snapshot.workAllowed,false);
  await s.time.advance(10000);assert.equal(s.runtime.starts,1);assert.equal(s.session.snapshot.retryAvailable,true);
  assert.equal(s.session.retry(),true);await tick();assert.equal(s.runtime.starts,2);
  s.reject();await s.time.advance(10000);assert.equal(s.runtime.starts,2);s.stop();
});
test("WSS retry does not start another HTTPS loop or another runtime",async()=>{
  const s=setup();await s.start();s.runtime.status="RETRY_REQUIRED";s.runtime.retryAvailable=true;
  s.session.onRuntimeStatus("RETRY_REQUIRED");assert.equal(s.session.snapshot.retryAvailable,true);
  const n=s.calls.length;assert.equal(s.session.retry(),true);
  assert.equal(s.runtime.retries,1);assert.equal(s.calls.length,n);assert.equal(s.runtime.starts,1);s.stop();
});
test("request deadline and explicit action fence delayed responses and old callbacks",async()=>{
  const s=setup();await s.start();s.ready();
  let resolve;s.state.handler=()=>new Promise(r=>{resolve=r;});s.recover();await s.time.advance(2000);
  const old=s.calls.at(-1),callback=s.time.callbacks()[0];
  s.state.handler=()=>reply("AUTH_REQUIRED");assert.equal(s.session.logout(),true);
  assert.equal(old.init.signal.aborted,true);resolve(reply("AUTHENTICATED"));await tick();
  callback();await tick();assert.equal(s.session.snapshot.state,"AUTH_REQUIRED");assert.equal(s.runtime.starts,1);
  s.stop();assert.equal(s.time.count(),0);
});
test("slow initial GET times out, rejects late result and respects finite window",async()=>{
  let resolve;const s=setup(()=>new Promise(r=>{resolve=r;}));await s.start();
  const first=s.calls[0];await s.time.advance(2500);assert.equal(first.init.signal.aborted,true);
  resolve(reply("AUTHENTICATED"));await tick();assert.equal(s.runtime.starts,0);
  assert.equal(s.session.snapshot.state,"UNAVAILABLE");s.stop();assert.equal(s.time.count(),0);
});
test("local Preview does not issue logout; failed PIN retains explicit auth state",async()=>{
  let s=setup(()=>reply("LOCAL_PREVIEW"));await s.start();assert.equal(s.session.logout(),false);s.stop();
  s=setup(path=>path.endsWith("/login")?reply("AUTH_REQUIRED",false):reply("AUTH_REQUIRED"));
  await s.start();assert.equal(s.session.login("incorrect"),true);await tick();
  assert.equal(s.session.snapshot.message,"Incorrect PIN.");assert.equal(s.session.snapshot.state,"AUTH_REQUIRED");
  assert.equal(s.runtime.starts,0);s.stop();
});
test("mounted WSS provider preserves demand eligibility and owns session lifecycle",()=>{
  const read=p=>readFileSync(new URL("../frontend/src/"+p,import.meta.url),"utf8");
  const provider=read("store/DataRuntimeProvider.tsx"),main=read("app/main.tsx");
  assert.match(provider,/transport.acquireIds\(ids,"Screen"\)/);
  assert.match(provider,/new PreviewSession\(transport/);
  assert.match(provider,/demandAvailable:transport.demandAvailable/);
  assert.match(provider,/\[enabled,demandAvailable,revision,transport,ids\]/);
  assert.match(main,/<WebStateProvider><WssDataRuntimeProvider><PowerProgressProvider><App/);
  assert.doesNotMatch(provider,/new DataTransport\(/);
  assert.match(provider,/session.start\(\)/);
  assert.match(provider,/session.stop\(\)/);
});

test("explicit Registry recovery cannot be repeatedly requested during session reconfirmation",async()=>{
  const s=setup();await s.start();s.ready();s.reject();
  let resolve;s.state.handler=()=>new Promise(r=>{resolve=r;});
  assert.equal(s.session.retry(),true);assert.equal(s.session.snapshot.retryAvailable,false);
  const count=s.calls.length;assert.equal(s.session.retry(),false);assert.equal(s.calls.length,count);
  resolve(reply("AUTHENTICATED"));await tick();assert.equal(s.runtime.starts,2);s.stop();
});

test("return from HUD-00 waits for fresh session confirmation, with no second loop",async()=>{
  const s=setup();await s.start();s.ready();assert.equal(s.session.snapshot.canLogout,true);
  let resolve;s.state.handler=()=>new Promise(r=>{resolve=r;});
  assert.equal(s.session.checkNow(),true);assert.equal(s.session.snapshot.pending,true);
  assert.equal(s.session.snapshot.workAllowed,false);assert.equal(s.session.snapshot.state,"CHECKING");
  const n=s.calls.length;assert.equal(s.session.checkNow(),false);assert.equal(s.calls.length,n);
  resolve(reply("AUTHENTICATED"));await tick();assert.equal(s.session.snapshot.pending,false);
  assert.equal(s.session.snapshot.workAllowed,true);assert.equal(s.runtime.starts,1);s.stop();
});
test("failed explicit return remains locked; later revocation clears work and logout eligibility",async()=>{
  const s=setup();await s.start();s.ready();s.state.handler=()=>{throw Error("offline");};
  assert.equal(s.session.checkNow(),true);await tick();
  assert.equal(s.session.snapshot.workAllowed,false);assert.equal(s.session.snapshot.pending,false);
  assert.equal(s.session.snapshot.canLogout,true);assert.equal(s.runtime.stops,0);
  s.state.handler=()=>reply("AUTH_REQUIRED");await s.time.advance(2000);
  assert.equal(s.session.snapshot.state,"AUTH_REQUIRED");assert.equal(s.session.snapshot.canLogout,false);
  assert.equal(s.runtime.stops,1);s.stop();
});
test("unconfirmed Logout is explicitly retryable even during failed HTTPS checks",async()=>{
  const s=setup();await s.start();s.ready();s.state.handler=()=>{throw Error("offline");};
  assert.equal(s.session.logout(),true);await tick();assert.equal(s.session.snapshot.logoutRequested,true);
  assert.equal(s.session.snapshot.canLogout,true);assert.equal(s.session.snapshot.workAllowed,false);
  s.state.handler=()=>reply("AUTH_REQUIRED");assert.equal(s.session.logout(),true);await tick();
  assert.equal(s.session.snapshot.logoutRequested,false);assert.equal(s.session.snapshot.canLogout,false);s.stop();
});

test("pre-auth storage status follows successful GET only and clears on loss, login and stop",async()=>{
  const s=setup(()=>reply("AUTH_REQUIRED",true,{storage_available:true}));
  await s.start();assert.equal(s.session.snapshot.storageAvailable,true);assert.equal(s.runtime.starts,0);
  s.state.handler=()=>reply("AUTH_REQUIRED",true,{storage_available:"true"});
  await s.time.advance(2000);assert.equal(s.session.snapshot.storageAvailable,null);
  s.state.handler=()=>reply("AUTH_REQUIRED",true,{storage_available:false});
  await s.time.advance(2000);assert.equal(s.session.snapshot.storageAvailable,false);
  s.state.handler=()=>reply("AUTH_REQUIRED",true,{storage_available:true});
  await s.time.advance(2000);assert.equal(s.session.snapshot.storageAvailable,true);
  let resolve;s.state.handler=()=>new Promise(r=>{resolve=r;});
  await s.time.advance(4500); assert.equal(s.session.snapshot.storageAvailable,null);
  resolve(reply("AUTH_REQUIRED",true,{storage_available:true}));await tick();
  assert.equal(s.session.snapshot.storageAvailable,null);
  s.state.handler=()=>reply("AUTH_REQUIRED",true,{storage_available:true});
  await s.time.advance(2000);assert.equal(s.session.snapshot.storageAvailable,true);
  s.state.handler=()=>reply("AUTHENTICATED",true,{storage_available:true});
  assert.equal(s.session.login("test"),true);await tick();
  assert.equal(s.session.snapshot.storageAvailable,null);assert.equal(s.runtime.starts,1);
  s.stop();assert.equal(s.session.snapshot.storageAvailable,null);
});

test("Observe is passwordless; admitted role comes from Backend and logout clears it",async()=>{
  const s=setup(path=>path.endsWith("/observe")?reply("AUTHENTICATED",true,{role:"OBSERVER"}):reply("AUTH_REQUIRED"));
  await s.start();assert.equal(s.session.snapshot.role,null);
  assert.equal(s.session.observe(),true);await tick();
  const post=s.calls.at(-1);assert.equal(post.path,"/api/v1/development/session/observe");
  assert.equal(post.init.method,"POST");assert.equal(post.init.body,undefined);
  assert.equal(s.session.snapshot.role,"OBSERVER");assert.equal(s.session.snapshot.workAllowed,false);
  s.ready();assert.equal(s.session.snapshot.workAllowed,true);assert.equal(s.session.login("111111"),false);
  assert.equal(s.session.logout(),true);await tick();
  assert.equal(s.session.snapshot.role,null);assert.equal(s.session.snapshot.workAllowed,false);s.stop();
});

test("Developer elevation uses separate PIN and re-synchronizes only after admitted role",async()=>{
  const s=setup(()=>reply("AUTHENTICATED",true,{role:"OBSERVER"}));await s.start();s.ready();
  s.state.handler=()=>reply("DEVELOPER_REQUIRED",false);
  assert.equal(s.session.elevateDeveloper("000000"),true);await tick();
  assert.equal(s.session.snapshot.role,"OBSERVER");assert.equal(s.runtime.starts,1);
  s.state.handler=()=>reply("DEVELOPER_OCCUPIED",false);
  assert.equal(s.session.elevateDeveloper("222222"),true);await tick();
  assert.equal(s.session.snapshot.role,"OBSERVER");assert.equal(s.runtime.starts,1);
  s.state.handler=()=>reply("AUTHENTICATED",true,{role:"DEVELOPER"});
  assert.equal(s.session.elevateDeveloper("222222"),true);await tick();
  const post=s.calls.at(-1);assert.equal(post.path,"/api/v1/development/session/developer");
  assert.equal(JSON.parse(post.init.body).pin,"222222");
  assert.equal(s.session.snapshot.role,"DEVELOPER");assert.equal(s.runtime.starts,2);
  assert.equal(s.session.snapshot.roleSynchronizing,true);
  assert.equal(s.runtime.stops,1);assert.equal(s.session.snapshot.workAllowed,false);
  s.ready();assert.equal(s.session.snapshot.workAllowed,true);
  assert.equal(s.session.snapshot.roleSynchronizing,false);
  assert.equal(s.session.elevateDeveloper("222222"),false);s.stop();
});

test("missing and unknown authenticated role fail closed",async()=>{
  for(const role of [undefined,"ADMIN"]){
    const s=setup(()=>reply("AUTHENTICATED",true,{role}));await s.start();
    assert.equal(s.session.snapshot.role,null);assert.equal(s.session.snapshot.workAllowed,false);
    assert.equal(s.runtime.starts,0);s.stop();
  }
});

test("role-aware shell wires Observe and real Developer PIN; Observer menu has no command views",()=>{
  const read=p=>readFileSync(new URL("../frontend/src/"+p,import.meta.url),"utf8");
  const shell=read("app/main.tsx"),main=read("screens/main_hud/MainHUD.tsx");
  assert.match(shell,/onObserve=.*sessionOwner\.observe\(\)/);
  assert.match(shell,/sessionOwner\.elevateDeveloper\(pin\)/);
  assert.match(shell,/inputBlocked=\{developerDialog\}/);
  assert.match(shell,/role==="DEVELOPER"&&screen==="developer"/);
  assert.match(main,/role==="OBSERVER"\?\["startup","main","status","developer"\]/);
  assert.match(main,/eligible&&\(powerProgress.available\|\|powerProgress.tracking\)&&<button className="menu-link menu-power"/);
  assert.doesNotMatch(main,/DeveloperAccessPreview/);
});

test("pre-auth camera projection is coarse, clears at loss and authorization",async()=>{
  const flags={inspection:"PARTIAL",course:"UNKNOWN",ready:1};
  const s=setup(()=>reply("AUTH_REQUIRED",true,{camera_availability:flags}));
  await s.start();assert.deepEqual(s.session.snapshot.cameraAvailability,flags);
  s.state.handler=()=>reply("AUTH_REQUIRED",true,{camera_availability:{inspection:"READY",course:"raw model"}});
  await s.time.advance(2000);assert.equal(s.session.snapshot.cameraAvailability,null);
  s.state.handler=()=>reply("AUTH_REQUIRED",true,{camera_availability:flags});
  await s.time.advance(2000);assert.deepEqual(s.session.snapshot.cameraAvailability,flags);
  s.state.handler=()=>{throw Error("offline");};
  await s.time.advance(2000);assert.equal(s.session.snapshot.cameraAvailability,null);
  s.stop();
});
