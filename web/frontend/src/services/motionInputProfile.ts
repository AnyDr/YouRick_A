// Approved HUD-02 defaults. Inputs are signed throw fractions, not speeds.
// Keep these independent of the selected Max Speed and hardware policy.
export const motionInputProfile = Object.freeze({
  driveDeadZone:0.10, turnDeadZone:0.15, slideDeadZone:0.125,
  driveExpo:0.40, turnExpo:0.60, slideExpo:0.50,
});

const deadZone=(x:number,d:number)=>Math.sign(x)*Math.max(0,Math.abs(x)-d)/(1-d);
const expo=(x:number,e:number)=>(1-e)*x+e*x*x*x;

export class SteeringCurve {
  #reversed=false;
  #turnHeld=false;
  #inhibited=false;
  reset(){this.#reversed=false;this.#turnHeld=false;this.#inhibited=false;}
  sample(x:number,y:number):{x:number;y:number} {
    if(!Number.isFinite(x)||!Number.isFinite(y)) {this.reset();return {x:0,y:0};}
    const p=motionInputProfile;
    let turn=deadZone(x,p.turnDeadZone),drive=deadZone(y,p.driveDeadZone);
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

export function shapeSlide(x:number):number {
  if(!Number.isFinite(x))return 0;
  const p=motionInputProfile;
  const v=deadZone(x,p.slideDeadZone);
  return v===0?0:expo(Math.max(-1,Math.min(1,v)),p.slideExpo);
}
