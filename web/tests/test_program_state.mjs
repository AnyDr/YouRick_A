import test from "node:test";
import assert from "node:assert/strict";
import { readProgram } from "../frontend/src/services/programState.ts";
const value={mode:"MAN",program:"IDLE",revision:1,namespace:"LIVE",logic_instance:"b9633b21-81ad-4b9d-a1be-40d87fdc4bf0"};
const record={value,source:"LIVE",validity:"VALID",producer:"robot.logic.program"};
test("program display requires a fresh authoritative state",()=>{
  assert.equal(readProgram(record).mode,"MAN");
  assert.equal(readProgram({...record,value:{...value,mode:"AUTO",revision:2}}).mode,"AUTO");
  for(const sample of [null,{...record,validity:"STALE"},{...record,validity:"SIGNAL_LOST"},
    {...record,source:"TEST"},{...record,producer:"other"},{...record,value:{...value,namespace:"TEST"}},
    {...record,value:{...value,revision:0}},{...record,value:{...value,logic_instance:"old"}}])
    assert.equal(readProgram(sample),null);
});
