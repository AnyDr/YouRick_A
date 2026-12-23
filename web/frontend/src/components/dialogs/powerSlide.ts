// Release must originate from the captured thumb's pointer, with valid travel.
export type SlideDrag={id:number;y:number;travel:number};
export function slideOffset(drag:SlideDrag,currentY:number):number{
  if(!Number.isFinite(drag.travel)||drag.travel<=0||!Number.isFinite(drag.y)||!Number.isFinite(currentY))return 0;
  return Math.max(0,Math.min(drag.travel,drag.y-currentY));
}
export function slideReleased(drag:SlideDrag|null,pointerId:number,currentY:number,disabled:boolean):boolean{
  return Boolean(!disabled&&drag&&drag.id===pointerId&&drag.travel>0&&slideOffset(drag,currentY)>=drag.travel*.95);
}
