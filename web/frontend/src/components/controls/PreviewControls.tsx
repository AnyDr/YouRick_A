import { useContext, useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type PointerEvent, type ReactNode } from "react";

import type {MotionPhase} from "../../services/manualMotion";
import {SteeringCurve,shapeSlide,manualThrow} from "../../services/motionInputProfile";
import { WorkInputBlocked } from "./WorkInputContext";

type Point = { x: number; y: number };
const zero = { x: 0, y: 0 };

function useCancelOnInterruption(cancel: () => void) {
  const latest = useRef(cancel);
  latest.current = cancel;
  useEffect(() => {
    const stop = () => latest.current();
    window.addEventListener("blur", stop);
    window.addEventListener("resize", stop);
    document.addEventListener("visibilitychange", stop);
    return () => {
      window.removeEventListener("blur", stop);
      window.removeEventListener("resize", stop);
      document.removeEventListener("visibilitychange", stop);
    };
  }, []);
}

// Visual gesture pad; optional isolated MAN input only. PTZ stays local preview.
export function GesturePad({ kind, disabled = false, onInput }: { kind: "motion" | "ptz" | "slide"; disabled?: boolean; onInput?:(phase:MotionPhase,x?:number,y?:number)=>void }) {
  const blocked = useContext(WorkInputBlocked);
  const unavailable = disabled || blocked;
  const slide = kind === "slide";
  const owner = useRef<{ id: number; start: Point; offset: Point; limit: number } | null>(null);
  const target = useRef<HTMLDivElement>(null);
  const range = useRef<HTMLDivElement>(null);
  const handle = useRef<HTMLDivElement>(null);
  const curve = useRef(new SteeringCurve());
  const latestInput=useRef(onInput);latestInput.current=onInput;
  const dismiss = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [origin, setOrigin] = useState<Point>(zero);
  const [grip, setGrip] = useState<Point>(zero);
  const [active, setActive] = useState(false);
  const [ring, setRing] = useState(false);
  function release(immediate = false) {
    const previous = owner.current;
    owner.current = null;
    curve.current.reset();
    if(previous)latestInput.current?.(immediate?"cancel":"up");
    if (previous && target.current?.hasPointerCapture(previous.id)) target.current.releasePointerCapture(previous.id);
    setActive(false);
    setGrip(zero);
    if (dismiss.current) clearTimeout(dismiss.current);
    if (immediate) { setRing(false); setOrigin(zero); }
    else dismiss.current = setTimeout(() => { setRing(false); setOrigin(zero); }, 300);
  }
  useCancelOnInterruption(() => release(true));
  useLayoutEffect(() => { if (unavailable) release(true); }, [unavailable]);
  useEffect(() => () => { if (dismiss.current) clearTimeout(dismiss.current); if(owner.current)latestInput.current?.("cancel");owner.current = null; }, []);
  function down(e: PointerEvent<HTMLDivElement>) {
    if (unavailable || owner.current || e.button !== 0) return;
    if (dismiss.current) clearTimeout(dismiss.current);
    const rect = e.currentTarget.getBoundingClientRect();
    // Slide stays centred in the existing track, even for an off-centre
    // touch. All inputs still start at neutral relative to the finger.
    const offset = slide ? zero : { x: e.clientX - rect.left - rect.width / 2, y: e.clientY - rect.top - rect.height / 2 };
    const scale = Math.max(1, Math.min(1.5, window.innerWidth / 800, window.innerHeight / 600));
    const limit = kind === "ptz" ? 40 * scale : manualThrow(kind,
      range.current?.getBoundingClientRect().width??0,handle.current?.getBoundingClientRect().width??0);
    if(limit<=6)return;
    curve.current.reset();
    owner.current = { id: e.pointerId, start: { x: e.clientX, y: e.clientY }, offset, limit };
    e.currentTarget.setPointerCapture(e.pointerId);
    setOrigin(offset); setGrip(offset); setActive(true); setRing(true);
    latestInput.current?.("down");
    e.preventDefault();
  }
  function move(e: PointerEvent<HTMLDivElement>) {
    const o = owner.current;
    if (unavailable || !o || o.id !== e.pointerId) return;
    const dx = e.clientX - o.start.x, dy = slide ? 0 : e.clientY - o.start.y;
    const divisor = Math.max(1, Math.hypot(dx, dy) / o.limit);
    setGrip({ x: o.offset.x + dx / divisor, y: o.offset.y + dy / divisor });
    // The visual grip saturates independently; shape original displacement
    // before unit-disc normalization, then preserve the existing sign mapping.
    const shaped=kind==="motion"?curve.current.sample(dx/o.limit,dy/o.limit,o.limit):
      slide?{x:shapeSlide(dx/o.limit,o.limit),y:0}:{x:dx/divisor/o.limit,y:dy/divisor/o.limit};
    latestInput.current?.("move",shaped.x,shaped.y);
  }
  function up(e: PointerEvent<HTMLDivElement>) { if (owner.current?.id === e.pointerId) release(); }
  function interrupted(e: PointerEvent<HTMLDivElement>) { if (owner.current?.id === e.pointerId) release(true); }
  return <div className={"preview-pad " + kind + (active ? " active" : "") + (unavailable ? " pad-disabled" : "")}>
    {slide && <div ref={range} className="slide-track"><span>←</span><span>→</span></div>}
    {!slide && <div ref={range} className={"pad-ring"+(ring?" visible":"")} style={{transform:"translate(calc(-50% + "+origin.x+"px), calc(-50% + "+origin.y+"px))"}}/>}
    <div ref={handle} className="pad-grip" style={{transform:"translate(calc(-50% + "+grip.x+"px), calc(-50% + "+grip.y+"px))"}}>
      {slide ? "SLIDE" : (["up","down","left","right"] as const).map(direction=>
        <svg key={direction} className={"pad-arrow arrow-"+direction} viewBox="0 0 26 26" aria-hidden="true">
          <path d="M13 24V2M6 9l7-7 7 7"/>
        </svg>)}
    </div>
    <div ref={target} className="pad-hit" aria-label={kind.toUpperCase()+" local test gesture"} role="application"
      aria-disabled={unavailable} onPointerDown={down} onPointerMove={move}
      onPointerUp={up} onPointerCancel={interrupted} onLostPointerCapture={interrupted}/>
  </div>;
}

export function HoldButton({ label, duration, onComplete, disabled, tone = "", children, className = "", hint }: {
  label: string; duration: number; onComplete: () => void; disabled?: boolean; tone?: string; children?:ReactNode; className?:string; hint?:string;
}) {
  const blocked = useContext(WorkInputBlocked);
  const unavailable = !!disabled || blocked;
  const owner = useRef<number | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const holdToken = useRef<symbol|null>(null);
  const ref = useRef<HTMLButtonElement>(null);
  const latest = useRef(onComplete); latest.current = onComplete;
  const [holding, setHolding] = useState(false);
  function cancel() {
    holdToken.current = null;
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    const id = owner.current;
    owner.current = null;
    if (id !== null && ref.current?.hasPointerCapture(id)) ref.current.releasePointerCapture(id);
    setHolding(false);
  }
  useCancelOnInterruption(cancel);
  useLayoutEffect(() => { cancel(); }, [label, unavailable, duration]);
  useEffect(() => () => { holdToken.current=null;owner.current=null;if (timer.current) clearTimeout(timer.current); }, []);
  function down(e: PointerEvent<HTMLButtonElement>) {
    if (unavailable || owner.current !== null || e.button !== 0) return;
    owner.current = e.pointerId;
    e.currentTarget.setPointerCapture(e.pointerId);
    setHolding(true);
    const token=Symbol();holdToken.current=token;
    timer.current = setTimeout(() => {
      if(holdToken.current!==token)return;
      holdToken.current=null;timer.current = null;
      if (owner.current !== null && ref.current && !ref.current.disabled) { setHolding(false); latest.current(); }
    }, duration);
    e.preventDefault();
  }
  function move(e: PointerEvent<HTMLButtonElement>) {
    if (unavailable || owner.current !== e.pointerId) return;
    const b = e.currentTarget.getBoundingClientRect();
    if (e.clientX < b.left || e.clientX > b.right || e.clientY < b.top || e.clientY > b.bottom) cancel();
  }
  function up(e: PointerEvent<HTMLButtonElement>) { if (owner.current === e.pointerId) cancel(); }
  return <button ref={ref} type="button" disabled={unavailable} title={hint??("Hold "+duration+" ms")}
    aria-label={label} className={"hold-control "+tone+(holding?" holding":"")+(className?" "+className:"")} style={{"--hold-time":duration+"ms"} as CSSProperties}
    onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onLostPointerCapture={up}>
    <span className="hold-fill" aria-hidden="true"/><span className="hold-fill-label">{children??label}</span>
  </button>;
}
