import {webTestPython} from "./regression_python.mjs";
import assert from "node:assert/strict";
import test from "node:test";
import {spawnSync} from "node:child_process";
import {fileURLToPath} from "node:url";
import {delimiter} from "node:path";
import {decodeRestMessage, decodeStateMessage, encodeStateRequest, advanceStateSequence,
  ProtocolError, MAX_MESSAGE_BYTES, MAX_DELTA_BYTES, MAX_STATE_REQUEST_BYTES}
  from "../frontend/src/services/stateProtocol.ts";

const rest = (payload={}, extra={}) => JSON.stringify({version:"1.0",type:"rest.registry",payload,...extra});
const state = (type="state.hello",seq=1,payload={},extra={}) =>
  JSON.stringify({version:"1.0",type,payload,stream_id:"s1",seq,...extra});
const rejected = (code, run) => assert.throws(run, error => error instanceof ProtocolError && error.code===code);
const decode = text => decodeRestMessage(text,"rest.registry");

test("REST bootstrap checks version, direction and expected endpoint",()=>{
  for (const version of ["1.0","1.1","1.123"]) {
    const raw=decode(rest({data:[1,2]}, {version,future:7}));
    assert.equal(raw.version,version); assert.equal(raw.future,7);
  }
  for(const version of ["2.0","0.9","1","01.0","1.01","1.0\n",1,null])
    rejected("UNSUPPORTED_VERSION",()=>decode(rest({}, {version})));
  rejected("UNSUPPORTED_TYPE",()=>decodeRestMessage(rest(),"rest.info"));
  rejected("UNSUPPORTED_TYPE",()=>decode(state()));
  rejected("UNSUPPORTED_TYPE",()=>decodeStateMessage(rest()));
  for(const fields of [{stream_id:"s"},{seq:1}])
    rejected("INVALID_MESSAGE",()=>decode(rest({},fields)));
});

test("strict direction allowlist and state sequence fields",()=>{
  for(const kind of ["state.hello","state.subscription","state.snapshot","state.delta",
    "state.event","state.heartbeat","state.error"])
    assert.equal(decodeStateMessage(state(kind)).type,kind);
  for(const kind of ["state.subscribe","state.unsubscribe","state.resync","control.request","state.future"])
    rejected("UNSUPPORTED_TYPE",()=>decodeStateMessage(state(kind)));
  for(const bad of [0,-1,true,null,2**53,1.5])
    rejected("INVALID_MESSAGE",()=>decodeStateMessage(state("state.snapshot",bad)));
  for(const token of ["1.0","1e0"])
    rejected("INVALID_MESSAGE",()=>decodeStateMessage(state().replace('"seq":1','"seq":'+token)));
  for(const id of ["","x".repeat(129),"bad id","s\n","é",42,null])
    rejected("INVALID_MESSAGE",()=>decodeStateMessage(state("state.hello",1,{}, {stream_id:id})));
  assert.equal(decodeStateMessage(state("state.delta",Number.MAX_SAFE_INTEGER)).seq,Number.MAX_SAFE_INTEGER);
  assert.equal(decodeStateMessage(state("state.delta",1,{}, {stream_id:"x".repeat(128)})).stream_id.length,128);
});

test("invalid JSON, payload and binary frames fail closed",()=>{
  for(const text of [[],null,new Uint8Array([0x7b,0x7d]),"[]","null","true","{}x","{",
    '{"version":"1.0","type":"rest.registry"}',rest([]),rest(null),rest("x")])
    rejected("INVALID_MESSAGE",()=>decode(text));
  for(const value of ["NaN","Infinity","1e999","9007199254740992","-9007199254740992"])
    rejected("INVALID_MESSAGE",()=>decode('{"version":"1.0","type":"rest.registry","payload":{"v":'+value+'}}'));
  // Python distinguishes float notation from integer literals; the frontend
  // does not silently reject valid finite float payloads.
  assert.equal(decode(rest({x:1e100})).payload.x,1e100);
});

test("duplicate keys including escaped aliases rejected in every object",()=>{
  for(const payload of ['{"a":1,"a":2}','{"a":1,"\\u0061":2}',
    '{"x":[{"id":1,"id":2}]}','{"__proto__":1,"__proto__":2}'])
    rejected("INVALID_MESSAGE",()=>decode('{"version":"1.0","type":"rest.registry","payload":'+payload+'}'));
  rejected("INVALID_MESSAGE",()=>decode('{"version":"1.0","version":"1.1","type":"rest.registry","payload":{}}'));
  const good={x:[{id:1},{id:2}],text:'"fake":1, \\ [ ] { }',nested:{x:1}};
  assert.deepEqual(decode(rest(good)).payload,good);
});

test("strict Unicode including escaped keys and raw surrogate",()=>{
  for(const payload of ['{"a":"\\ud800"}','{"\\udc00":1}','{"a":"\\ud800x"}',
    '{"a":"' + String.fromCharCode(0xd800) + '"}'])
    rejected("INVALID_MESSAGE",()=>decode('{"version":"1.0","type":"rest.registry","payload":'+payload+'}'));
  assert.equal(decode('{"version":"1.0","type":"rest.registry","payload":{"a":"\\ud83d\\ude00"}}').payload.a,"😀");
});

test("UTF-8 exact byte caps including whitespace and multibyte payloads",()=>{
  for(const [kind,limit] of [["state.snapshot",MAX_MESSAGE_BYTES],["state.delta",MAX_DELTA_BYTES]]) {
    const base=state(kind,1,{text:""});
    const room=limit-Buffer.byteLength(base);
    const value="é".repeat(Math.floor(room/2))+"a".repeat(room%2);
    const exact=state(kind,1,{text:value});
    assert.equal(Buffer.byteLength(exact),limit);
    assert.equal(decodeStateMessage(exact).payload.text,value);
    rejected("MESSAGE_TOO_LARGE",()=>decodeStateMessage(exact+" "));
    rejected("MESSAGE_TOO_LARGE",()=>decodeStateMessage(state(kind,1,{text:value+"é"})));
  }
  rejected("MESSAGE_TOO_LARGE",()=>decode("x".repeat(MAX_MESSAGE_BYTES+1)));
  // Small byte count but disproportionate nesting is not needed for Preview.
  rejected("INVALID_MESSAGE",()=>decode('{"version":"1.0","type":"rest.registry","payload":{"x":'+"[".repeat(65)+"0"+"]".repeat(65)+"}}"));
});

test("only explicit read-only requests are encoded",()=>{
  const subscribe={type:"state.subscribe",payload:{group:"computing",interval_ms:1000,request_id:"r1"}};
  const fixed=encodeStateRequest("s1",subscribe);
  assert.deepEqual(JSON.parse(fixed),{version:"1.0",stream_id:"s1",...subscribe});
  assert.ok(Buffer.byteLength(fixed)<=MAX_STATE_REQUEST_BYTES);
  for(const r of [{type:"state.subscribe",payload:{group:"test",interval_ms:null}},
    {type:"state.unsubscribe",payload:{group:"test"}},{type:"state.resync",payload:{request_id:"r2"}}])
    assert.deepEqual(JSON.parse(encodeStateRequest("s1",r)),{version:"1.0",stream_id:"s1",...r});
  for(const payload of [{group:"test"},{group:"test",interval_ms:-1},{group:"test",interval_ms:1.5},
    {group:"test",interval_ms:2147483648},{group:"test",interval_ms:true},{group:"bad group",interval_ms:null},
    {group:"test",interval_ms:null,request_id:null}])
    rejected("INVALID_REQUEST",()=>encodeStateRequest("s1",{type:"state.subscribe",payload}));
  rejected("INVALID_REQUEST",()=>encodeStateRequest("s1",{type:"state.resync",payload:{request_id:"r",group:"test"}}));
  rejected("INVALID_REQUEST",()=>encodeStateRequest("s1",{type:"state.unsubscribe",payload:{group:"test",interval_ms:1}}));
  rejected("UNSUPPORTED_TYPE",()=>encodeStateRequest("s1",{type:"control.request",payload:{}}));
  rejected("INVALID_MESSAGE",()=>encodeStateRequest("",subscribe));
});

test("stream cursor advances only at continuous sequence and fresh hello",()=>{
  const hello=decodeStateMessage(state()), next=decodeStateMessage(state("state.heartbeat",2));
  rejected("HELLO_REQUIRED",()=>advanceStateSequence(null,next));
  rejected("HELLO_REQUIRED",()=>advanceStateSequence(null,decodeStateMessage(state("state.hello",2))));
  const c1=advanceStateSequence(null,hello);
  assert.deepEqual(c1,{streamId:"s1",seq:1});
  assert.ok(Object.isFrozen(c1));
  const c2=advanceStateSequence(c1,next);
  assert.deepEqual(c2,{streamId:"s1",seq:2});
  for(const seq of [1,2,4,50])
    rejected("SEQUENCE_GAP",()=>advanceStateSequence(c2,decodeStateMessage(state("state.delta",seq))));
  rejected("STREAM_MISMATCH",()=>advanceStateSequence(c2,decodeStateMessage(state("state.delta",3,{}, {stream_id:"s2"}))));
  rejected("UNEXPECTED_HELLO",()=>advanceStateSequence(c2,hello));
  assert.equal(c2.seq,2);
  assert.deepEqual(advanceStateSequence(null,decodeStateMessage(state("state.hello",1,{}, {stream_id:"s2"}))),
    {streamId:"s2",seq:1});
});

test("actual Python encoder and browser codec interoperate in both directions",{timeout:15000},()=>{
  const backend=fileURLToPath(new URL("../backend",import.meta.url));
  const requests=[
    {type:"state.subscribe",payload:{group:"test",interval_ms:null,request_id:"a"}},
    {type:"state.subscribe",payload:{group:"computing",interval_ms:1000}},
    {type:"state.unsubscribe",payload:{group:"test"}},
    {type:"state.resync",payload:{request_id:"b"}}
  ];
  const invalids=[
    state("state.hello",1,{}, {version:"2.0"}),
    state("control.request"),
    state().replace('"seq":1','"seq":1e0'),
    state().replace('"payload":{}','"payload":{"a":1,"a":2}'),
    state().replace('"payload":{}','"payload":{"a":"\\ud800"}'),
    state().replace('"payload":{}','"payload":{"a":9007199254740992}')
  ];
  const child=spawnSync(webTestPython(),["-B","-c",`
import json, sys
from sdh_fixture import fixture_gateway
from app.protocol import encode_message, decode_message, STATE_CLIENT_TYPES, STATE_SERVER_TYPES, ProtocolError
from app.sessions.subscriptions import SubscriptionPlan
gateway = fixture_gateway()
registry = gateway.registry_payload()
plan = SubscriptionPlan(registry["groups"])
input_data = json.load(sys.stdin)
messages = [decode_message(t, allowed_types=STATE_CLIENT_TYPES) for t in input_data["requests"]]
errors = []
for text in input_data["invalids"]:
    try:
        decode_message(text, allowed_types=STATE_SERVER_TYPES)
    except ProtocolError as error:
        errors.append(error.code.value)
    else:
        errors.append(None)
ack = [plan.change(m["type"], m["payload"]) for m in messages[:3]]
plan.resync(messages[3]["payload"], now=1)
assert plan.snapshot() == {"computing": 1000}
assert plan.next_due()[1].resync_request_id == "b"
print(json.dumps({
 "decoded": messages,
 "errors": errors,
 "registry": encode_message("rest.registry", registry),
 "ack": encode_message("state.subscription", ack[0], stream_id="s1", seq=2),
 "snapshot": encode_message("state.snapshot", gateway.snapshot("test"), stream_id="s1", seq=3)
}))
`],{env:{...process.env,PYTHONPATH:[backend,fileURLToPath(new URL(".",import.meta.url))].join(delimiter)},input:JSON.stringify({requests:requests.map(r=>encodeStateRequest("s1",r)),invalids}),
    encoding:"utf8",timeout:10000});
  assert.ifError(child.error); assert.equal(child.status,0,child.stderr);
  const raw=JSON.parse(child.stdout);
  assert.deepEqual(raw.decoded,requests.map(r=>({version:"1.0",stream_id:"s1",...r})));
  const errors=invalids.map(text=>{
    try { decodeStateMessage(text); return null; }
    catch(error) { assert.ok(error instanceof ProtocolError); return error.code; }
  });
  assert.deepEqual(errors,raw.errors);
  assert.ok(errors.every(code=>code!==null));
  const registry=decode(raw.registry).payload;
  assert.equal(registry.registry.parameters.length,40);
  assert.equal(Object.values(registry.assignments).filter(x=>x==="LIVE").length,16);
  assert.equal(Object.values(registry.assignments).filter(x=>x==="TEST").length,24);
  assert.equal(decodeStateMessage(raw.ack).payload.request_id,"a");
  const snapshot=decodeStateMessage(raw.snapshot).payload;
  assert.equal(snapshot.records.length,24);
  assert.ok(snapshot.records.every(r=>r.source==="TEST"));
});
