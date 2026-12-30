import test from "node:test";
import assert from "node:assert/strict";
import {shapeMotion,shapeSlide,manualThrow} from "../frontend/src/services/motionInputProfile.ts";

const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-12,`${a} != ${b}`);
test("independent dead zones, approved Expo, signs and full throw",()=>{
  for(const sign of [-1,1]){
    assert.deepEqual(shapeMotion(sign*.15,sign*.10),{x:0,y:0});
    near(shapeMotion(0,sign*.55).y,sign*.35);
    near(shapeMotion(sign*.575,0).x,sign*.275);
    near(shapeMotion(0,sign).y,sign);
    near(shapeMotion(sign,0).x,sign);
    near(shapeSlide(sign*.5625),sign*.3125);
    near(shapeSlide(sign*4),sign);
    assert.equal(shapeSlide(sign*.125),0);
  }
});
test("direct yaw retains sign through forward, pure pivot and reverse",()=>{
  for(const sign of [-1,1]){
    for(const y of [-.6,0,.6]){
      const v=shapeMotion(sign*.6,y,85);
      assert.equal(Math.sign(v.x),sign);
      assert.equal(Math.sign(v.y),Math.sign(y));
    }
  }
});
test("horizontal sector has exact boundary and continuous translation",()=>{
  const edge=.8*Math.tan(10*Math.PI/180);
  for(const sign of [-1,1]){
    for(const direction of [-1,1]){
      const pivot=shapeMotion(sign*.8,direction*edge,85);
      assert.equal(pivot.y,0);
      assert.equal(Math.sign(pivot.x),sign);
      const outside=shapeMotion(sign*.8,direction*(edge+1e-6),85);
      assert.ok(Math.abs(outside.y)>0 && Math.abs(outside.y)<1e-5);
      near(outside.x,pivot.x);
      assert.ok(Math.abs(shapeMotion(sign*.8,direction*(edge+.1),85).y)>Math.abs(outside.y));
      assert.equal(shapeMotion(sign*3,direction*3*Math.tan(10*Math.PI/180),85).y,0);
    }
  }
});
test("original displacement normalized after per-axis dead zones; bounded mixed axes",()=>{
  for(const x of [-10,-1,-.2,0,.2,1,10])
    for(const y of [-10,-1,-.2,0,.2,1,10]){
      const v=shapeMotion(x,y);
      assert.ok(Math.hypot(v.x,v.y)<=1+1e-12);
    }
  assert.deepEqual(shapeMotion(NaN,1),{x:0,y:0});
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
      assert.deepEqual(shapeMotion(sign*6/size,sign*4/size,size),{x:0,y:0});
      near(shapeMotion(sign,0,size).x,sign);
      near(shapeMotion(0,sign,size).y,sign);
      assert.equal(shapeSlide(sign*5/size,size),0);
      near(shapeSlide(sign,size),sign);
      assert.ok(Math.abs(shapeSlide(sign*20/size,size))<Math.abs(shapeSlide(sign*20/40,40)));
    }
  }
  assert.deepEqual(shapeMotion(1,1,6),{x:0,y:0});
  assert.equal(shapeSlide(1,5),0);
});
