import test from "node:test";
import assert from "node:assert/strict";
import {registerHooks} from "node:module";
const hook=registerHooks({resolve(specifier,context,next){return next(context.parentURL?.endsWith("/controlChannel.ts")&&specifier==="./stateProtocol"?"./stateProtocol.ts":specifier,context);}});
const {ControlChannel}=await import("../frontend/src/services/controlChannel.ts");hook.deregister();

function fixture(){
  const sockets=[],timers=new Map();let id=0;
  const channel=new ControlChannel({origin:"https://192.168.10.2:8000",onChange:()=>{},
    createSocket:url=>{const s={url,readyState:1,sent:[],close(){this.readyState=3;},send(raw){this.sent.push(JSON.parse(raw));}};sockets.push(s);return s;},
    schedule:(cb,ms)=>{timers.set(++id,{cb,ms});return id;},cancel:id=>timers.delete(id)});
  const fire=()=>{assert.equal(timers.size,1);const [key,x]=[...timers][0];timers.delete(key);x.cb();};
  const stream="1".repeat(32),generation="2".repeat(32),lease="3".repeat(32),stateStream="4".repeat(32);
  const msg=(type,seq,payload,s=sockets.at(-1))=>s.onmessage({data:JSON.stringify({version:"1.0",type,stream_id:stream,seq,payload})});
  const view=(owned=true,other={})=>({state:owned?"HELD":"INHIBITED",generation,lease_id:owned?lease:null,owner_role:owned?"INSPECTOR":null,owned,link_warning:false,reason:"INITIAL",protection_active:false,accepted:true,hardware_dispatch:false,reserved_role:null,reservation_seconds:null,...other});
  channel.start(stateStream);
  msg("control.hello",1,{hardware_dispatch:false});
  assert.equal(sockets[0].sent[0].type,"control.bind");
  assert.equal(sockets[0].sent[0].payload.state_stream,stateStream);
  return {channel,sockets,timers,fire,msg,view,generation,lease};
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
  fire();assert.equal(sockets.at(-1).sent.at(-1).type,"control.status");
  assert.equal(sockets.at(-1).sent.some(x=>x.type==="control.take"),false);
  channel.stop();assert.equal(f.timers.size,0);
});
test("explicit action during status wait is sent once, not replayed across disconnected or changed generation",()=>{
  let f=fixture();f.msg("control.snapshot",2,f.view(false));f.fire();
  assert.equal(f.channel.take(),true);assert.equal(f.channel.take(),false);
  f.msg("control.snapshot",3,f.view(false));
  assert.equal(f.sockets[0].sent.at(-1).type,"control.take");
  f.sockets[0].onclose();f.fire();f.msg("control.hello",1,{hardware_dispatch:false});
  f.msg("control.snapshot",2,f.view(false));
  assert.equal(f.sockets[1].sent.length,1);f.channel.stop();
  f=fixture();f.msg("control.snapshot",2,f.view(false));f.fire();assert.equal(f.channel.take(),true);
  f.msg("control.snapshot",3,f.view(false,{generation:"5".repeat(32)}));
  assert.equal(f.sockets[0].sent.at(-1).type,"control.status");f.channel.stop();
});
test("malformed server snapshot clears local authority",()=>{
  const f=fixture();
  f.msg("control.snapshot",2,f.view(true,{hardware_dispatch:true}));
  assert.equal(f.channel.snapshot.view,null);f.channel.stop();
});

test("action feedback is server-confirmed and survives status polling",()=>{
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
  f.fire();assert.equal(f.sockets[0].sent.at(-1).type,"control.status");
  f.msg("control.snapshot",3,f.view(false,{state:"RESERVED",reserved_role:"DEVELOPER",reservation_seconds:181}));
  assert.equal(f.channel.snapshot.view,null);f.channel.stop();
});

const {controlStatus,reservationTime}=await import("../frontend/src/services/controlPresentation.ts");
test("one server-derived status for all screens; no false override on Developer standby",()=>{
  const f=fixture();f.msg("control.snapshot",2,f.view(false,{state:"HELD",owner_role:"INSPECTOR"}));
  assert.equal(controlStatus("DEVELOPER",f.channel.snapshot),"STANDBY");
  f.fire();f.msg("control.snapshot",3,f.view(false,{state:"HELD",owner_role:"DEVELOPER"}));
  assert.equal(controlStatus("INSPECTOR",f.channel.snapshot),"OVERRIDDEN");
  f.fire();f.msg("control.snapshot",4,f.view(false,{state:"RESERVED",reserved_role:"DEVELOPER",reservation_seconds:180}));
  assert.equal(controlStatus("INSPECTOR",f.channel.snapshot),"RESERVED");
  assert.equal(reservationTime(f.channel.snapshot.view.reservation_seconds),"03:00");
  f.fire();f.msg("control.snapshot",5,f.view(true,{owner_role:"INSPECTOR"}));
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
