import { useContext, useEffect, useLayoutEffect, useRef, useState, type PointerEvent } from "react";
import { WorkInputBlocked } from "../../components/controls/WorkInputContext";
import sample from "../../assets/test-viewer.svg";

type Point={x:number;y:number};
type Size={w:number;h:number};
type View={zoom:number;x:number;y:number};
type Tool="Marker"|"Rectangle"|"Note";
type Mark={id:number;kind:Tool;start:Point;end:Point;text:string;time?:number};
type Media={id:string;kind:"photo"|"video";src:string;width:number;height:number;label:string};
type Props={onClose:()=>void;media?:Media;onPrevious?:()=>void;onNext?:()=>void;onRetake?:()=>void;readOnly?:boolean};
const testMedia:Media={id:"test-viewer-art",kind:"photo",src:sample,width:2400,height:1800,label:"TEST · Illustrative blade surface"};
const initialView:View={zoom:1,x:0,y:0};
const bound=(n:number,min:number,max:number)=>Math.max(min,Math.min(max,n));
const distance=(a:Point,b:Point)=>Math.hypot(a.x-b.x,a.y-b.y);
const midpoint=(a:Point,b:Point)=>({x:(a.x+b.x)/2,y:(a.y+b.y)/2});

export function MediaViewer({media=testMedia,...props}:Props) {
  return <Viewer key={media.id} media={media} {...props}/>;
}
function Viewer({media,onClose,onPrevious,onNext,onRetake,readOnly=false}:Omit<Props,"media">&{media:Media}) {
  const blocked=useContext(WorkInputBlocked);
  const stage=useRef<HTMLDivElement>(null);
  const video=useRef<HTMLVideoElement>(null);
  const [size,setSize]=useState<Size>({w:window.innerWidth,h:window.innerHeight});
  const [natural,setNatural]=useState<Size>({w:media.width,h:media.height});
  const fit=Math.min(size.w/natural.w,size.h/natural.h);
  const maxZoom=Math.max(1,1/fit);
  const [view,setView]=useState<View>(initialView);
  const latestView=useRef(view);
  const [error,setError]=useState(false);
  const [loaded,setLoaded]=useState(false);
  const [panel,setPanel]=useState(false);
  const [chrome,setChrome]=useState(true);
  const [tool,setTool]=useState<Tool|null>(null);
  const [showMarks,setShowMarks]=useState(true);
  const [marks,setMarks]=useState<Mark[]>([]);
  const [draft,setDraft]=useState<Mark|null>(null);
  const [drawing,setDrawing]=useState<Mark|null>(null);
  const [leave,setLeave]=useState<(()=>void)|null>(null);
  const [playing,setPlaying]=useState(false);
  const [time,setTime]=useState(0);
  const [duration,setDuration]=useState(0);
  const ids=useRef(0);
  const pointers=useRef(new Map<number,Point>());
  const gesture=useRef<{start:Point;moved:boolean;multi:boolean;mark?:Mark}|null>(null);
  const lastTap=useRef<{time:number;point:Point}|null>(null);

  function updateView(next:View) {
    const zoom=bound(next.zoom,1,maxZoom);
    const dx=Math.max(0,(natural.w*fit*zoom-size.w)/2),dy=Math.max(0,(natural.h*fit*zoom-size.h)/2);
    const v={zoom,x:bound(next.x,-dx,dx),y:bound(next.y,-dy,dy)};
    latestView.current=v;setView(v);
  }
  useEffect(()=>{
    const node=stage.current;if(!node)return;
    const measure=()=>{setSize({w:Math.max(1,node.clientWidth),h:Math.max(1,node.clientHeight)});latestView.current=initialView;setView(initialView);pointers.current.clear();gesture.current=null;lastTap.current=null;setDrawing(null);};
    measure();
    const observer=typeof ResizeObserver!=="undefined"?new ResizeObserver(measure):null;
    observer?.observe(node);window.addEventListener("resize",measure);
    const cancel=()=>{pointers.current.clear();gesture.current=null;lastTap.current=null;setDrawing(null);};
    window.addEventListener("blur",cancel);document.addEventListener("visibilitychange",cancel);
    return ()=>{observer?.disconnect();window.removeEventListener("resize",measure);window.removeEventListener("blur",cancel);document.removeEventListener("visibilitychange",cancel);};
  },[]);
  useLayoutEffect(()=>{
    if(!blocked)return;
    const ids=[...pointers.current.keys()];
    pointers.current.clear();gesture.current=null;lastTap.current=null;setDrawing(null);
    for(const id of ids)if(stage.current?.hasPointerCapture(id))stage.current.releasePointerCapture(id);
    video.current?.pause();
  },[blocked]);
  const point=(e:PointerEvent<HTMLDivElement>):Point=>{
    const b=e.currentTarget.getBoundingClientRect();return {x:e.clientX-b.left-size.w/2,y:e.clientY-b.top-size.h/2};
  };
  function normalized(p:Point,clamp=false):Point|null {
    const v=latestView.current;
    const x=(p.x-v.x)/(natural.w*fit*v.zoom)+0.5,y=(p.y-v.y)/(natural.h*fit*v.zoom)+0.5;
    return clamp?{x:bound(x,0,1),y:bound(y,0,1)}:x>=0&&x<=1&&y>=0&&y<=1?{x,y}:null;
  }
  function down(e:PointerEvent<HTMLDivElement>) {
    if(blocked||e.button!==0||error||draft||leave||pointers.current.size>=2)return;
    const p=point(e);pointers.current.set(e.pointerId,p);e.currentTarget.setPointerCapture(e.pointerId);
    if(pointers.current.size===2){if(gesture.current){gesture.current.multi=true;gesture.current.mark=undefined;}setDrawing(null);lastTap.current=null;return;}
    gesture.current={start:p,moved:false,multi:false};
    if(panel&&tool&&marks.length<100){
      const n=normalized(p);if(!n)return;
      video.current?.pause();
      const mark:Mark={id:++ids.current,kind:tool,start:n,end:n,text:"",...(media.kind==="video"?{time:video.current?.currentTime??0}:{})};
      gesture.current.mark=mark;
      if(tool==="Rectangle")setDrawing(mark);
    }
  }
  function move(e:PointerEvent<HTMLDivElement>) {
    const old=pointers.current.get(e.pointerId),g=gesture.current;if(blocked||!old||!g||draft||leave)return;
    const before=[...pointers.current.values()],p=point(e);pointers.current.set(e.pointerId,p);
    const v=latestView.current;
    if(pointers.current.size===2){
      const after=[...pointers.current.values()],a=midpoint(before[0],before[1]),b=midpoint(after[0],after[1]);
      const len=distance(before[0],before[1]);if(len<2)return;
      const zoom=bound(v.zoom*distance(after[0],after[1])/len,1,maxZoom),ratio=zoom/v.zoom;
      updateView({zoom,x:b.x-(a.x-v.x)*ratio,y:b.y-(a.y-v.y)*ratio});return;
    }
    if(distance(g.start,p)>6)g.moved=true;
    if(g.mark&&!g.multi){
      if(g.mark.kind==="Rectangle"){g.mark={...g.mark,end:normalized(p,true)??g.mark.start};setDrawing(g.mark);}
      return;
    }
    if(!g.multi||v.zoom>1)updateView({...v,x:v.x+p.x-old.x,y:v.y+p.y-old.y});
  }
  function up(e:PointerEvent<HTMLDivElement>,cancel=false) {
    if(blocked||!pointers.current.has(e.pointerId))return;
    const p=point(e),g=gesture.current;pointers.current.delete(e.pointerId);
    if(cancel){pointers.current.clear();gesture.current=null;lastTap.current=null;setDrawing(null);return;}
    if(pointers.current.size)return;
    gesture.current=null;setDrawing(null);
    if(!g||g.multi)return;
    if(g.mark){
      if(g.mark.kind==="Rectangle"){
        const end=normalized(p,true)??g.mark.end;
        if(distance(g.start,p)>10&&Math.abs(end.x-g.mark.start.x)>0.003&&Math.abs(end.y-g.mark.start.y)>0.003)setDraft({...g.mark,end});
      }else if(!g.moved)setDraft(g.mark);
      return;
    }
    if(!g.moved&&!(panel&&tool)){
      const now=Date.now(),prev=lastTap.current;
      if(prev&&now-prev.time<330&&distance(prev.point,p)<28){
        const v=latestView.current,zoom=v.zoom>1?1:maxZoom,ratio=zoom/v.zoom;
        updateView({zoom,x:p.x-(p.x-v.x)*ratio,y:p.y-(p.y-v.y)*ratio});lastTap.current=null;setChrome(true);
      }else{lastTap.current={time:now,point:p};if(!panel)setChrome(c=>!c);}
    }
  }
  function navigate(action:()=>void) {
    if(draft)setLeave(()=>action);else action();
  }
  function commit() {
    if(!draft||(draft.kind==="Note"&&!draft.text.trim()))return;
    const saved=draft;setMarks(prev=>prev.some(m=>m.id===saved.id)?prev.map(m=>m.id===saved.id?saved:m):[...prev,saved].slice(0,100));setDraft(null);
  }
  function chooseMark(m:Mark) {
    if(draft)return;
    if(media.kind==="video"&&m.time!==undefined&&video.current){video.current.pause();video.current.currentTime=m.time;}
    setShowMarks(true);setDraft({...m});
  }
  const imageWidth=natural.w*fit*view.zoom,imageHeight=natural.h*fit*view.zoom;
  const displayed=showMarks?[...marks.filter(m=>m.id!==draft?.id),...(draft?[draft]:[]),...(drawing?[drawing]:[])]:[];
  function renderMark(m:Mark) {
    const x=m.start.x*natural.w,y=m.start.y*natural.h,ex=m.end.x*natural.w,ey=m.end.y*natural.h;
    const r=8/(fit*view.zoom),stroke=m.id===draft?.id||m.id===drawing?.id?"#fde68a":"#63b3ff";
    return <g key={m.id} stroke={stroke} strokeWidth="2" fill="none">
      {m.kind==="Rectangle"?<rect x={Math.min(x,ex)} y={Math.min(y,ey)} width={Math.abs(ex-x)} height={Math.abs(ey-y)} vectorEffect="non-scaling-stroke" fill="#63b3ff12"/>:
        <><circle cx={x} cy={y} r={r} vectorEffect="non-scaling-stroke" fill="#10182077"/><path d={m.kind==="Note"?`M${x-r/2} ${y-r/3}h${r}m${-r} ${r/2}h${r*.75}`:`M${x-r/2} ${y}h${r}M${x} ${y-r/2}v${r}`} vectorEffect="non-scaling-stroke"/></>}
    </g>;
  }
  return <main className="media-viewer">
    <div className="viewer-stage" ref={stage} onPointerDown={down} onPointerMove={move} onPointerUp={e=>up(e)} onPointerCancel={e=>up(e,true)} onLostPointerCapture={e=>up(e,true)}>
      {!error&&<div className="viewer-image" style={{width:imageWidth,height:imageHeight,left:size.w/2+view.x-imageWidth/2,top:size.h/2+view.y-imageHeight/2}}>
        {media.kind==="photo"?<img src={media.src} alt={media.label} draggable={false} onError={()=>setError(true)} onLoad={e=>{const el=e.currentTarget;if(el.naturalWidth&&el.naturalHeight){if(readOnly&&(el.naturalWidth!==media.width||el.naturalHeight!==media.height)){setError(true);return;}setNatural({w:el.naturalWidth,h:el.naturalHeight});setLoaded(true);}}}/>:
          <video ref={video} src={media.src} playsInline preload="metadata" onError={()=>setError(true)} onPlay={()=>setPlaying(true)} onPause={()=>setPlaying(false)}
            onTimeUpdate={e=>setTime(e.currentTarget.currentTime)} onLoadedMetadata={e=>{const el=e.currentTarget;setDuration(Number.isFinite(el.duration)?el.duration:0);if(el.videoWidth&&el.videoHeight)setNatural({w:el.videoWidth,h:el.videoHeight});}}/>}
        <svg className="viewer-marks" viewBox={`0 0 ${natural.w} ${natural.h}`} aria-hidden="true">{displayed.map(renderMark)}</svg>
      </div>}
      {readOnly&&!error&&!loaded&&<div className="viewer-error">Preparing full-resolution diagnostic image…</div>}
      {error&&<div className="viewer-error">MEDIA UNAVAILABLE · Missing or unsupported source</div>}
    </div>
    <div className="viewer-status">{media.label} · {view.zoom===1?"FIT":"ZOOM"}</div>
    <div className="viewer-top">
      {chrome&&<><button type="button" onClick={()=>updateView(initialView)}>Fit</button><button type="button" onClick={()=>updateView({zoom:maxZoom,x:0,y:0})}>1:1</button>
      {!readOnly&&<button type="button" aria-pressed={panel} disabled={error} onClick={()=>{if(!draft){setPanel(p=>!p);setTool(null);}}}>Annotation</button>}</>}
      <button type="button" className="viewer-close" onClick={()=>navigate(onClose)} aria-label="Close viewer"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 5l14 14M19 5 5 19"/></svg></button>
    </div>
    {chrome&&(onPrevious||onNext||onRetake)&&<div className="viewer-context">{onPrevious&&<button type="button" onClick={()=>navigate(onPrevious)}>Previous</button>}{onRetake&&<button type="button" onClick={()=>navigate(onRetake)}>Retake</button>}{onNext&&<button type="button" onClick={()=>navigate(onNext)}>Next</button>}</div>}
    {media.kind==="video"&&!error&&chrome&&<div className="viewer-playback"><button type="button" onClick={()=>{if(playing)video.current?.pause();else void video.current?.play().catch(()=>setError(true));}}>{playing?"Pause":"Play"}</button><input type="range" min={0} max={duration||1} step={0.1} value={time} aria-label="Seek" onChange={e=>{if(video.current)video.current.currentTime=Number(e.currentTarget.value);}}/><span>{Math.floor(time)} / {Math.floor(duration)} s</span></div>}
    {panel&&<aside className="viewer-tools" aria-label="Annotation tools">
      <div className="viewer-tool-buttons">{(["Marker","Rectangle","Note"] as const).map(t=><button type="button" disabled={!!draft||marks.length>=100} key={t} aria-pressed={tool===t} onClick={()=>{setTool(tool===t?null:t);setShowMarks(true);}}>{t}</button>)}
      <button type="button" aria-pressed={!showMarks} onClick={()=>setShowMarks(v=>!v)}>{showMarks?"Hide marks":"Show marks"}</button></div>
      {draft?<div className="viewer-edit"><strong>{draft.kind}</strong><textarea aria-label="Annotation text" placeholder={draft.kind==="Note"?"Note text":"Optional comment"} value={draft.text} maxLength={500} onChange={e=>setDraft({...draft,text:e.target.value})}/>
        <button type="button" disabled={draft.kind==="Note"&&!draft.text.trim()} onClick={commit}>Save TEST mark</button>
        <button type="button" onClick={()=>setDraft(null)}>Cancel</button>
        {marks.some(m=>m.id===draft.id)&&<button type="button" onClick={()=>{setMarks(prev=>prev.filter(m=>m.id!==draft.id));setDraft(null);}}>Delete</button>}
      </div>:<div className="viewer-mark-list">{marks.map((m,i)=><button type="button" key={m.id} onClick={()=>chooseMark(m)}>{m.kind} {i+1}{m.text?" · "+m.text:""}</button>)}</div>}
      <small>TEST annotations · memory only</small>
    </aside>}
    {leave&&<div className="overlay" onClick={()=>setLeave(null)}><section className="dialog" role="dialog" aria-modal="true" onClick={e=>e.stopPropagation()}><h2>Unfinished annotation</h2><p>Discard unsaved TEST changes?</p><div className="actions"><button type="button" onClick={()=>setLeave(null)}>Continue editing</button><button type="button" onClick={()=>{setDraft(null);leave();}}>Discard</button></div></section></div>}
  </main>;
}
