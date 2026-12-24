import {useDataRuntime} from "../../store/DataRuntimeProvider";
import { useContext, useEffect, useLayoutEffect, useRef, useState, type Dispatch, type SetStateAction, type CSSProperties } from "react";
import { WorkInputBlocked } from "../../components/controls/WorkInputContext";
import { StatusTray } from "../../components/navigation/StatusTray";
import { WorkingMenu, type TestMission } from "../main_hud/MainHUD";
import type { StatusTab } from "../system_status/StatusWidgets";

type Light = { brightness:number; cct:number };
type Search = { brightness:number; on:boolean };
export type LightingDraft = { zones:Light[]; selected:number[]; mid:Search; far:Search };
export const initialLightingDraft:LightingDraft={zones:Array.from({length:8},()=>({brightness:60,cct:4500})),selected:[0,1,2,3,4,5,6,7],mid:{brightness:70,on:true},far:{brightness:40,on:false}};

type SearchKey = "mid" | "far";
function SearchBeam({kind, light, forward=false}: {kind:SearchKey; light?:Search; forward?:boolean}) {
  const active=!!light&&light.on&&light.brightness>0;
  // Both representations show the same local draft, never measured light output.
  const level=active&&light?0.25+0.65*light.brightness/100:0;
  const appearance={"--beam-level":level} as CSSProperties;
  return <svg viewBox={forward?"0 0 32 34":"0 0 100 48"}
    className={(forward?"course-lamp":"search-beam")+(active?" beam-active":"")}
    style={appearance} aria-hidden="true">
    {forward?<><rect x="10" y="24" width="12" height="7" rx="2"/><path className="beam-cone" d={kind==="mid"?"M11 24L3 10h26l-8 14Z":"M13 24L12 2h8l-1 22Z"}/></>:
      <><rect x="4" y="16" width="18" height="16" rx="3"/><path className="beam-cone" d={kind==="mid"?"M22 18L90 3v42L22 30Z":"M22 20L96 16v16L22 28Z"}/></>}
  </svg>;
}

// Read-only diagnostics use this same topology without a draft or command callback.
export function LightingSchematic({draft,adjusting,onToggle}: {draft?:LightingDraft;adjusting?:boolean;onToggle?:(z:number)=>void}) {
  const selected=draft?.selected??[];
  return <div className="robot-schematic"><div className="robot-front">FRONT</div>
    <div className="course-head" aria-label="CAM05 and paired search lights">
      <SearchBeam kind="far" light={draft?.far} forward/><SearchBeam kind="mid" light={draft?.mid} forward/>
      <div className="course-camera">CAM05</div>
      <SearchBeam kind="mid" light={draft?.mid} forward/><SearchBeam kind="far" light={draft?.far} forward/>
    </div>
    {Array.from({length:4},(_,i)=><div className="light-pair" key={i}>
      {[i,i+4].map((z,j)=>{
        const zone=draft?.zones[z];
        const label=<><strong>Z{z+1} {selected.includes(z)?"✓":""}</strong><small>{zone?zone.brightness+"% · "+zone.cct+"K":"—% · —K"}</small></>;
        return <div key={z} style={{gridColumn:j===0?1:3,gridRow:1}}>{onToggle?<button type="button" disabled={adjusting}
          className={"light-zone"+(selected.includes(z)?" selected-zone":"")+(zone?.brightness===0?" off-zone":"")}
          aria-pressed={selected.includes(z)} onClick={()=>onToggle(z)}>{label}</button>:<div className="light-zone zone-readonly">{label}</div>}</div>;
      })}
      <span className="camera-label">CAM0{i+1}</span>
    </div>)}
    <div className="robot-front">REAR</div>
  </div>;
}

export function LightRange({ title,value,min,max,step,unit,onChange,disabled,onStart,onEnd,gradient,resetKey }: {
  title:string; value:number|null|undefined; min:number; max:number; step:number; unit:string;
  onChange:(v:number)=>void; disabled?:boolean; onStart?:()=>void; onEnd?:()=>void; gradient?:boolean; resetKey?:string;
}) {
  const blocked=useContext(WorkInputBlocked);
  return <label className="light-range"><span><strong>{title}</strong><b>{value===null?"MIXED":value===undefined?"—":value+unit}</b></span>
    <input key={resetKey} type="range" min={min} max={max} step={step} disabled={disabled||blocked} value={value??min}
      className={(value==null?"mixed ":"")+(gradient?"cct":"")}
      onPointerDown={onStart} onPointerUp={onEnd} onPointerCancel={onEnd} onLostPointerCapture={onEnd}
      onChange={e=>{if(!blocked)onChange(Number(e.currentTarget.value));}}/>
    <small><span>{min}{unit}</span><span>{max}{unit}</span></small>
  </label>;
}
type Props = { onDeveloper:()=>void; onSettings:()=>void; onArchive:()=>void; draft:LightingDraft; onDraft:Dispatch<SetStateAction<LightingDraft>>; mission:TestMission;
  onSetup?:()=>void; onBack:()=>void; onMain:()=>void; onStatus:(t:StatusTab)=>void; onStartup:()=>void; onLogout?:()=>void };
export function LightingControl({draft,onDraft,mission,onSetup,onBack,onMain,onStatus,onStartup,onLogout,onArchive,onSettings,onDeveloper}:Props) {
  const recoveryBlocked=useContext(WorkInputBlocked);
  const {sessionState,control}=useDataRuntime();
  const blocked=recoveryBlocked||(sessionState.state!=="LOCAL_PREVIEW"&&(!control.view?.owned||control.view.link_warning));
  const [menu,setMenu]=useState(false);
  const frozen=useRef<number[]|null>(null);
  const [adjusting,setAdjusting]=useState(false);
  const selected=draft.selected;
  function setSelected(next:number[]) { if (!frozen.current) onDraft(prev=>({...prev,selected:next})); }
  function toggle(z:number) { if(!frozen.current)onDraft(prev=>({...prev,selected:prev.selected.includes(z)?prev.selected.filter(x=>x!==z):[...prev.selected,z]})); }
  function common(field:keyof Light):number|null|undefined {
    if (!selected.length) return undefined;
    const v=draft.zones[selected[0]][field];
    return selected.every(z=>draft.zones[z][field]===v)?v:null;
  }
  function begin() { if(blocked)return;if(!frozen.current)frozen.current=[...selected];setAdjusting(true); }
  function end() { frozen.current=null;setAdjusting(false); }
  useEffect(()=>{
    const stop=()=>{frozen.current=null;setAdjusting(false);};
    window.addEventListener("pointerup",stop);window.addEventListener("pointercancel",stop);window.addEventListener("blur",stop);document.addEventListener("visibilitychange",stop);
    return ()=>{window.removeEventListener("pointerup",stop);window.removeEventListener("pointercancel",stop);window.removeEventListener("blur",stop);document.removeEventListener("visibilitychange",stop);};
  },[]);
  useLayoutEffect(()=>{end();},[blocked,control.view?.generation]);
  useEffect(()=>{if(mission.mode==="AUTO")end();},[mission.mode]);
  function update(field:keyof Light,v:number) {
    if (blocked||mission.mode==="AUTO") return;
    const ids=frozen.current??selected;
    onDraft(prev=>({...prev,zones:prev.zones.map((zone,z)=>ids.includes(z)?{...zone,[field]:v}:zone)}));
  }
  function search(key:"mid"|"far",value:Partial<Search>) { if(blocked)return;onDraft(prev=>({...prev,[key]:{...prev[key],...value}})); }
  return <main className="working-screen lighting-screen">
    <StatusTray onStatus={onStatus} onMenu={()=>setMenu(true)}/>
    <header className="system-top lighting-top"><h1>Lighting Control</h1><button className="lighting-back" type="button" onClick={onBack}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19 12H5m7-7-7 7 7 7"/></svg><span>Back</span></button></header>
    <div className="lighting-layout">
      <section className="system-card light-schematic">
        <h2>Inspection Zones <small>{selected.length} / 8 selected</small></h2>
        <LightingSchematic draft={draft} adjusting={adjusting} onToggle={toggle}/>
        <div className="selection-actions"><button disabled={adjusting} type="button" onClick={()=>setSelected([0,1,2,3,4,5,6,7])}>Select All</button><button disabled={adjusting} type="button" onClick={()=>setSelected([])}>Clear Selection</button></div>
      </section>
      <section className="system-card inspection-settings"><h2>Inspection Lighting</h2>
        <div className="inspection-ranges">
          <LightRange title="Brightness" value={common("brightness")} min={0} max={100} step={5} unit="%" disabled={blocked||!selected.length||mission.mode==="AUTO"} resetKey={control.view?.generation} onStart={begin} onEnd={end} onChange={v=>update("brightness",v)}/>
          <LightRange title="Color temperature" value={common("cct")} min={2700} max={6500} step={100} unit=" K" gradient disabled={blocked||!selected.length||mission.mode==="AUTO"} resetKey={control.view?.generation} onStart={begin} onEnd={end} onChange={v=>update("cct",v)}/>
          {mission.mode==="AUTO"&&<p className="muted">AUTO layout · inspection lighting read-only</p>}
        </div>
      </section>
      <section className="system-card search-schematic"><h2>Search Beams <small>CAM05</small></h2>
        {(["mid","far"] as const).map(key=><div className="search-beam-row" key={key}>
          <SearchBeam kind={key} light={draft[key]}/>
          <div><strong>{key.toUpperCase()}</strong><small>{draft[key].on?"ON":"OFF"} · {draft[key].brightness}%</small></div>
        </div>)}
      </section>
      <section className="system-card search-settings"><h2>Search Lighting</h2>
          {(["mid","far"] as const).map(key=><div className="search-control" key={key}><div className="search-toggle"><strong>{key.toUpperCase()}</strong><button type="button" aria-pressed={draft[key].on} disabled={blocked} className={draft[key].on?"search-on":""} onClick={()=>search(key,{on:!draft[key].on})}>{draft[key].on?"ON":"OFF"}</button></div>
            <LightRange title="Stored brightness" disabled={blocked} resetKey={control.view?.generation} value={draft[key].brightness} min={0} max={100} step={5} unit="%" onChange={brightness=>search(key,{brightness})}/>
          </div>)}
      </section>
      <p className="muted compact lighting-note">TEST values are local drafts from the reference layout. No applied or measured light output.</p>
    </div>
    {menu&&<WorkingMenu current="lighting" onDeveloper={()=>{setMenu(false);onDeveloper();}} onSettings={()=>{setMenu(false);onSettings();}} onArchive={()=>{setMenu(false);onArchive();}} onSetup={mission.program==="IDLE"?onSetup:undefined} onClose={()=>setMenu(false)} onMain={onMain} onLighting={()=>setMenu(false)} onStatus={()=>onStatus("Overview")} onStartup={onStartup} onLogout={onLogout}/>}
  </main>;
}
