import {spawnSync} from "node:child_process";
import test from "node:test";
import assert from "node:assert/strict";
import {fileURLToPath} from "node:url";
import {webTestPython} from "./regression_python.mjs";
import {checkContracts} from "./contract_probe.mjs";

function payloads(){
  const process=spawnSync(webTestPython(),["-B",fileURLToPath(new URL("./contract_payloads.py",import.meta.url))],{encoding:"utf8",timeout:10000});
  assert.equal(process.status,0,process.stderr);
  return JSON.parse(process.stdout);
}
test("actual NativeOwnership projection satisfies Control parser",()=>checkContracts({controls:payloads().controls}));
test("actual SDH DataGateway projection satisfies State parser",()=>checkContracts({states:payloads().states}));

test("empty LIVE exception does not admit missing provenance for observed data or TEST",()=>{
  const states=payloads().states;
  const sample=states[0].snapshots.find(s=>s.records.some(r=>r.validity==="UNINITIALIZED"&&r.source===null));
  assert.ok(sample);
  for(const mutation of [{value:0},{producer:"fake"},{validity:"VALID"},{source:"TEST"}]){
    const body=structuredClone(sample);
    const record=body.records.find(r=>r.validity==="UNINITIALIZED"&&r.source===null);
    Object.assign(record,mutation);
    assert.throws(()=>checkContracts({states:[{registry:states[0].registry,snapshots:[body]}]}));
  }
});
