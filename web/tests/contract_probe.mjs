// Feed server-generated JSON through the production browser admission logic.
// No browser-specific mocks of validation and no normalization in the probe.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {registerHooks} from "node:module";
import {DataSynchronization,parseRegistry} from "../frontend/src/services/dataSynchronization.ts";
import {WebStateStore} from "../frontend/src/store/webStateStore.ts";
const hook=registerHooks({resolve(specifier,context,next){
  return next(context.parentURL?.endsWith("/controlChannel.ts")&&["./stateProtocol","./manualMotion"].includes(specifier)?specifier+".ts":specifier,context);
}});
const {ControlChannel}=await import("../frontend/src/services/controlChannel.ts");
hook.deregister();

export function checkContracts({controls=[],states=[]}){
  assert.ok(controls.length+states.length>0,"No server payloads");
  for(const payload of controls){
    let socket;
    const channel=new ControlChannel({origin:"https://127.0.0.1:8000",onChange:()=>{},
      createSocket:()=>socket={readyState:1,send(){},close(){this.readyState=3;}},
      schedule:()=>1,cancel(){}});
    const message=(type,seq,payload)=>socket.onmessage({data:JSON.stringify({version:"1.0",type,seq,stream_id:"2".repeat(32),payload})});
    channel.start("1".repeat(32));
    message("control.hello",1,{hardware_dispatch:false});
    message("control.snapshot",2,payload);
    assert.deepEqual(channel.snapshot.view,payload,"Control parser rejected server projection");
    channel.stop();
  }
  for(const {registry,snapshots} of states){
    const store=new WebStateStore();
    const data=new DataSynchronization(store,()=>0,{schedule:()=>1,cancel(){}});
    data.initialize(parseRegistry(registry));
    for(const body of snapshots){
      assert.equal(data.accept(body.group,body,null),true,"State parser rejected server projection");
      for(const record of body.records){
        const admitted=store.getData(record.id);
        assert.equal(admitted.source,record.source);
        if(record.validity==="UNINITIALIZED")assert.deepEqual(admitted,record);
      }
    }
    data.reset();
  }
}
if(process.argv[1]&&new URL(import.meta.url).pathname===process.argv[1]){
  checkContracts(JSON.parse(readFileSync(0,"utf8")));
  console.log("BROWSER_CONTRACT_PASS");
}
