// Inputs are signed throw fractions, not speeds. Preserve the reference
// 4/6/5 CSS-pixel dead zones when the operator gets a larger working throw.
export const motionInputProfile = Object.freeze({
  driveDeadZonePx:4, turnDeadZonePx:6, slideDeadZonePx:5,
  driveExpo:0.40, turnExpo:0.60, slideExpo:0.50,
  pivotSectorSlope:Math.tan(10*Math.PI/180),
});

// The centred grip must fit within its own track/ring. No change to PTZ.
export function manualThrow(kind:"motion"|"slide",rangeWidth:number,gripWidth:number):number {
  if(!Number.isFinite(rangeWidth)||!Number.isFinite(gripWidth)||gripWidth<=0)return 0;
  return Math.max(0,Math.min(kind==="slide"?90:85,(rangeWidth-gripWidth)/2-2));
}

const deadZone=(x:number,d:number)=>Math.sign(x)*Math.max(0,Math.abs(x)-d)/(1-d);
const expo=(x:number,e:number)=>(1-e)*x+e*x*x*x;

// Direct yaw: horizontal sign is independent of forward/reverse travel.
// A +/-10 degree horizontal sector yields pure pivot. Subtract the sector
// boundary before Expo so translation enters continuously, not as a step.
export function shapeMotion(x:number,y:number,throwPx=40):{x:number;y:number} {
  const p=motionInputProfile;
  if(!Number.isFinite(x)||!Number.isFinite(y)||!Number.isFinite(throwPx)||throwPx<=p.turnDeadZonePx)return {x:0,y:0};
  const sector=Math.abs(x)*p.pivotSectorSlope;
  const driveDead=p.driveDeadZonePx/throwPx;
  const threshold=Math.max(driveDead,sector);
  const denominator=1-Math.max(driveDead,Math.min(1,Math.abs(x))*p.pivotSectorSlope);
  let drive=Math.sign(y)*Math.max(0,Math.abs(y)-threshold)/denominator;
  let turn=deadZone(x,p.turnDeadZonePx/throwPx);
  const scale=Math.max(1,Math.hypot(turn,drive));
  turn/=scale;drive/=scale;
  if(!Number.isFinite(turn)||!Number.isFinite(drive))return {x:0,y:0};
  return {x:turn===0?0:expo(turn,p.turnExpo),y:drive===0?0:expo(drive,p.driveExpo)};
}

export function shapeSlide(x:number,throwPx=40):number {
  if(!Number.isFinite(x)||!Number.isFinite(throwPx)||throwPx<=motionInputProfile.slideDeadZonePx)return 0;
  const p=motionInputProfile;
  const v=deadZone(x,p.slideDeadZonePx/throwPx);
  return v===0?0:expo(Math.max(-1,Math.min(1,v)),p.slideExpo);
}
