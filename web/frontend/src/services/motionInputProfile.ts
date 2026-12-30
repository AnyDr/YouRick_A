// Inputs are signed throw fractions, not speeds. Preserve the reference
// 4/6/5 CSS-pixel dead zones when the operator gets a larger working throw.
export const motionInputProfile = Object.freeze({
  driveDeadZonePx:4, turnDeadZonePx:6, slideDeadZonePx:5,
  driveExpo:0.40, turnExpo:0.60, slideExpo:0.50,
});

// The centred grip must fit within its own track/ring. No change to PTZ.
export function manualThrow(kind:"motion"|"slide",rangeWidth:number,gripWidth:number):number {
  if(!Number.isFinite(rangeWidth)||!Number.isFinite(gripWidth)||gripWidth<=0)return 0;
  return Math.max(0,Math.min(kind==="slide"?90:85,(rangeWidth-gripWidth)/2-2));
}

const deadZone=(x:number,d:number)=>Math.sign(x)*Math.max(0,Math.abs(x)-d)/(1-d);
const expo=(x:number,e:number)=>(1-e)*x+e*x*x*x;

export class SteeringCurve {
  #reversed=false;
  #turnHeld=false;
  #inhibited=false;
  reset(){this.#reversed=false;this.#turnHeld=false;this.#inhibited=false;}
  sample(x:number,y:number,throwPx=40):{x:number;y:number} {
    if(!Number.isFinite(x)||!Number.isFinite(y)||!Number.isFinite(throwPx)||throwPx<=motionInputProfile.turnDeadZonePx) {this.reset();return {x:0,y:0};}
    const p=motionInputProfile;
    let turn=deadZone(x,p.turnDeadZonePx/throwPx),drive=deadZone(y,p.driveDeadZonePx/throwPx);
    const scale=Math.max(1,Math.hypot(turn,drive));
    turn/=scale;drive/=scale;
    // Screen +Y is reverse. Invert yaw for reverse automotive steering.
    // A held steering axis may never automatically invert on transition.
    const reverse=drive>0;
    if(turn===0)this.#inhibited=false;
    else if(this.#turnHeld&&reverse!==this.#reversed)this.#inhibited=true;
    this.#reversed=reverse;this.#turnHeld=turn!==0;
    return {x:this.#inhibited||turn===0?0:expo(turn,p.turnExpo)*(reverse?-1:1),
      y:drive===0?0:expo(drive,p.driveExpo)};
  }
}

export function shapeSlide(x:number,throwPx=40):number {
  if(!Number.isFinite(x)||!Number.isFinite(throwPx)||throwPx<=motionInputProfile.slideDeadZonePx)return 0;
  const p=motionInputProfile;
  const v=deadZone(x,p.slideDeadZonePx/throwPx);
  return v===0?0:expo(Math.max(-1,Math.min(1,v)),p.slideExpo);
}
