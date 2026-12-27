import { useLayoutEffect, useRef, useState } from "react";

export type Parameter = "maxSpeed" | "startOffset";
// Reference illustration values only; no Hardware Profile or admitted limit yet.
const testSpeeds = [0.25, 0.50, 0.75, 1.00, 1.25];
const rowHeight = 48;
export type ParameterDraft = Record<Parameter,number|null>;
export const emptyParameterDraft:ParameterDraft={maxSpeed:null,startOffset:null};
export function validDraftParameter(parameter:Parameter,value:number) {
  return parameter==="maxSpeed"?testSpeeds.includes(value):
    Number.isFinite(value)&&value>=0&&/^\d+(\.\d{1,2})?$/.test(String(value));
}

export function ParameterPopup({parameter,value,onApply,onClose}: {
  parameter:Parameter; value:number|null; onApply:(v:number)=>void; onClose:()=>void;
}) {
  const speed = parameter==="maxSpeed";
  const [index,setIndex] = useState(()=>Math.max(0,testSpeeds.indexOf(value??0.25)));
  const [offset,setOffset] = useState(value===null?"0.00":value.toFixed(2));
  const wheel = useRef<HTMLDivElement>(null);
  useLayoutEffect(()=>{if(wheel.current)wheel.current.scrollTop=index*rowHeight;},[]);
  const parsed = Number(offset);
  const valid = speed || (offset.trim()!=="" && /^\d+(\.\d{0,2})?$/.test(offset.trim())&&validDraftParameter(parameter,parsed));
  return <div className="parameter-overlay" onClick={onClose}>
    <section className="parameter-popup" role="dialog" aria-label={speed?"Max Speed test":"Start Offset test"} onClick={e=>e.stopPropagation()}>
      <header><h2>{speed?"MAX SPEED":"START OFFSET"}</h2><button type="button" onClick={onClose} aria-label="Cancel">×</button></header>
      <small className="parameter-test">TEST · LOCAL ONLY</small>
      {speed?<div className="picker-frame">
        <div className="picker-focus" aria-hidden="true"/>
        <div className="speed-wheel" ref={wheel} onScroll={e=>setIndex(Math.max(0,Math.min(testSpeeds.length-1,Math.round(e.currentTarget.scrollTop/rowHeight))))}>
          {testSpeeds.map((v,i)=><button type="button" key={v} className={index===i?"wheel-selected":""} aria-pressed={index===i}
            onClick={()=>{setIndex(i);if(wheel.current)wheel.current.scrollTop=i*rowHeight;}}>{v.toFixed(2)} m/s</button>)}
        </div>
      </div>:<label className="offset-field">Distance from root (m)<input type="text" inputMode="decimal" value={offset} onChange={e=>setOffset(e.target.value.replace(",","."))}/></label>}
      <button className="parameter-apply" type="button" disabled={!valid} onClick={()=>{if(valid)onApply(speed?testSpeeds[index]:parsed);}}>APPLY</button>
    </section>
  </div>;
}
