import test from "node:test";
import assert from "node:assert/strict";
import {SteeringCurve,shapeSlide,manualThrow} from "../frontend/src/services/motionInputProfile.ts";

const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-12,`${a} != ${b}`);
test("independent dead zones, approved Expo, signs and full throw",()=>{
  for(const sign of [-1,1]){
    const c=new SteeringCurve();
    assert.deepEqual(c.sample(sign*.15,sign*.10),{x:0,y:0});
    c.reset();near(c.sample(0,sign*.55).y,sign*.35);
    c.reset();near(c.sample(sign*.575,0).x,sign*.275);
    c.reset();near(c.sample(0,sign).y,sign);
    c.reset();near(c.sample(sign,0).x,sign);
    near(shapeSlide(sign*.5625),sign*.3125);
    near(shapeSlide(sign*4),sign);
    assert.equal(shapeSlide(sign*.125),0);
  }
});
test("automotive reversal cannot invert held steering; reset at neutral",()=>{
  const c=new SteeringCurve();
  assert.ok(c.sample(.6,-.6).x>0);
  assert.equal(c.sample(.6,.6).x,0);
  assert.equal(c.sample(.6,0).x,0);
  assert.equal(c.sample(.15,.6).x,0);
  assert.ok(c.sample(.6,.6).x<0);
  assert.equal(c.sample(.6,0).x,0);
  c.reset();assert.ok(c.sample(.6,0).x>0);
});
test("original displacement normalized after per-axis dead zones; bounded mixed axes",()=>{
  for(const x of [-10,-1,-.2,0,.2,1,10])
    for(const y of [-10,-1,-.2,0,.2,1,10]){
      const v=new SteeringCurve().sample(x,y);
      assert.ok(Math.hypot(v.x,v.y)<=1+1e-12);
    }
  const c=new SteeringCurve();assert.deepEqual(c.sample(NaN,1),{x:0,y:0});
  assert.equal(shapeSlide(Infinity),0);
});

test("manual throw uses available ring and track, leaving the grip inside",()=>{
  near(manualThrow("motion",236,40),85);
  near(manualThrow("motion",152,26),61);
  near(manualThrow("slide",256,86),83);
  near(manualThrow("slide",300,86),90);
  assert.equal(manualThrow("slide",40,50),0);
  assert.equal(manualThrow("motion",0,NaN),0);
});
test("larger working throw keeps the neutral zone in CSS pixels and full throw at one",()=>{
  for(const sign of [-1,1]){
    for(const size of [61,80,85,90]){
      let c=new SteeringCurve();
      assert.deepEqual(c.sample(sign*6/size,sign*4/size,size),{x:0,y:0});
      near(c.sample(sign,0,size).x,sign);
      c.reset();near(c.sample(0,sign,size).y,sign);
      assert.equal(shapeSlide(sign*5/size,size),0);
      near(shapeSlide(sign,size),sign);
      assert.ok(Math.abs(shapeSlide(sign*20/size,size))<Math.abs(shapeSlide(sign*20/40,40)));
    }
  }
  assert.deepEqual(new SteeringCurve().sample(1,1,6),{x:0,y:0});
  assert.equal(shapeSlide(1,5),0);
});
