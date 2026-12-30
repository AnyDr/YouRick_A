import { useEffect, useRef, useState } from "react";
import { useDataRuntime, useLiveGroup } from "../../store/DataRuntimeProvider";
import { SAFETY_IDS, safetyPresentation, EVENT_SEVERITY_FILTERS, eventSeverityPressed, eventSeverityMatches, type EventSeverity, type EventSeverityFilter } from "./livePresentation";
import { Card, Unknown } from "./StatusWidgets";

type EventRow = {
  event_id:string; sequence:string; source:string; severity:string; phase:string;
  code:string; reason_code:string|null; role:string;
  observed_monotonic_ns:string; observed_utc_ns:string|null;
  producer_instance?:string; boot_id?:string; request_id?:string|null;
  operation_id?:string|null; condition_id?:string|null; sha256?:string;
};
type Page = {generation:string;records:EventRow[];next_before_sequence:string|null;
  status:{normal_count:number;critical_count:number;normal_limit:number;critical_limit:number;
    rejected_capacity:number;rejected_conflict:number;uncertain_writes:number}};
const isDecimal=(v:unknown):v is string=>typeof v==="string"&&/^[1-9][0-9]{0,18}$/.test(v);
const title=(v:string)=>v.replaceAll("_"," ").toLowerCase().replace(/^./,s=>s.toUpperCase());
const descriptions:Record<string,string>={
  SCH_OWNERSHIP_HELD:"Control ownership assigned",
  SCH_OWNERSHIP_INHIBITED:"Control ownership inhibited",
  SCH_OWNERSHIP_FREE:"Control ownership free",
  SCH_OWNERSHIP_RESERVED:"Control ownership reserved",
  SSM_RESTRICTION_REASON:"Safety restriction observed",
  SSM_RESTRICTION_DELIVERY:"Safety restriction delivery",
  LOGIC_MODE_MAN:"Manual mode",
  LOGIC_MODE_AUTO:"Automatic mode",
  LOGIC_PROGRAM_IDLE:"Program idle",
};
function eventTime(row:EventRow) {
  if(row.observed_utc_ns&&isDecimal(row.observed_utc_ns)){
    const date=new Date(Number(BigInt(row.observed_utc_ns)/1000000n));
    if(Number.isFinite(date.getTime()))return date.toLocaleString("en-GB",{year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23",timeZoneName:"short"});
  }
  const seconds=Number(BigInt(row.observed_monotonic_ns)/1000000000n);
  return "Boot + "+Math.floor(seconds/3600)+"h "+Math.floor(seconds%3600/60)+"m "+seconds%60+"s";
}
async function fetchPage(cursor:string|null,signal:AbortSignal):Promise<Page>{
  const response=await fetch("/api/v1/events"+(cursor?"?before="+encodeURIComponent(cursor):""),
    {credentials:"same-origin",cache:"no-store",signal});
  if(!response.ok)throw new Error(String(response.status));
  const page=await response.json() as Page;
  if(!page||typeof page.generation!=="string"||!Array.isArray(page.records)||page.records.length>16||
    page.next_before_sequence!==null&&!isDecimal(page.next_before_sequence)||!page.status||
    !page.records.every(r=>typeof r.event_id==="string"&&isDecimal(r.sequence)&&
      isDecimal(r.observed_monotonic_ns)&&(r.observed_utc_ns===null||isDecimal(r.observed_utc_ns))&&typeof r.source==="string"&&typeof r.code==="string"&&
      typeof r.severity==="string"&&typeof r.phase==="string"&&typeof r.role==="string"))
    throw new Error("Invalid event page");
  return page;
}

function ActiveConditions(){
  const safety=useLiveGroup(SAFETY_IDS);
  const current=safetyPresentation(safety.records[SAFETY_IDS[0]],safety.status==="READY");
  return <section className="event-active">
    <div className="status-banner"><strong>SSM · {current.label}</strong><span>{current.detail}</span></div>
    {current.denied?<p>Physical execution restricted · current SSM observation</p>:
      <p>Current safety restrictions cannot be confirmed.</p>}
    <p className="muted">Other live condition sources are not integrated. History is not used to infer active faults.</p>
  </section>;
}

function History({severity,onSeverity,query,onQuery,source,onSource,period,onPeriod}:{
  severity:readonly EventSeverity[];onSeverity:(v:EventSeverityFilter)=>void;query:string;onQuery:(v:string)=>void;
  source:string;onSource:(v:string)=>void;period:string;onPeriod:(v:string)=>void;
}){
  const {sessionState}=useDataRuntime();
  const allowed=sessionState.workAllowed&&(sessionState.role==="INSPECTOR"||sessionState.role==="DEVELOPER");
  const [rows,setRows]=useState<EventRow[]>([]);
  const [cursor,setCursor]=useState<string|null>(null);
  const [status,setStatus]=useState<Page["status"]|null>(null);
  const [state,setState]=useState<"LOADING"|"READY"|"UNAVAILABLE">("LOADING");
  const [pending,setPending]=useState<Page|null>(null);
  const [busy,setBusy]=useState(false);
  const anchor=useRef<string|null>(null);
  const request=useRef<AbortController|null>(null);
  const generation=useRef<string|null>(null);
  const epoch=useRef(0);
  const initialized=useRef(false);
  function applyLatest(page:Page){
    setRows(page.records);setCursor(page.next_before_sequence);setPending(null);
    anchor.current=page.records[0]?.sequence??null;generation.current=page.generation;initialized.current=true;
  }
  async function load(kind:"latest"|"older"|"poll",before:string|null=null){
    if(!allowed||request.current)return;
    const id=epoch.current,controller=new AbortController();request.current=controller;setBusy(true);
    const timeout=window.setTimeout(()=>controller.abort(),2500);
    try{
      const page=await fetchPage(before,controller.signal);
      if(id!==epoch.current)return;
      setState("READY");setStatus(page.status);
      if(kind==="latest"||!initialized.current)applyLatest(page);
      else if(kind==="older"){
        if(page.generation!==generation.current){setState("UNAVAILABLE");return;}
        setRows(old=>{
          const seen=new Set(old.map(r=>r.event_id));
          const unique=page.records.filter(r=>!seen.has(r.event_id));
          // A user-requested older window replaces the current window when
          // the bounded client cache is full; automatic refresh never does.
          return old.length+unique.length>256?page.records:[...old,...unique];
        });setCursor(page.next_before_sequence);
      }else if((page.records[0]?.sequence??null)!==anchor.current||page.generation!==generation.current)setPending(page);
    }catch(error){
      if(id!==epoch.current)return;
      setState("UNAVAILABLE");
      if(error instanceof Error&&(error.message==="401"||error.message==="403")){
        setRows([]);setCursor(null);setStatus(null);setPending(null);anchor.current=null;initialized.current=false;
      }
    }finally{
      window.clearTimeout(timeout);
      if(request.current===controller){request.current=null;setBusy(false);}
    }
  }
  useEffect(()=>{
    epoch.current++;setRows([]);setCursor(null);setStatus(null);setPending(null);anchor.current=null;
    generation.current=null;initialized.current=false;setBusy(false);setState(allowed?"LOADING":"UNAVAILABLE");
    if(allowed)void load("latest");
    const timer=window.setInterval(()=>{if(!document.hidden)void load("poll");},5000);
    return ()=>{epoch.current++;window.clearInterval(timer);request.current?.abort();request.current=null;};
  },[allowed,sessionState.role]);
  const sources=[...new Set(rows.map(r=>r.source))].sort();
  const utcAvailable=rows.some(r=>r.observed_utc_ns!==null);
  const search=query.trim().toLowerCase();
  const selected=rows.filter(r=>eventSeverityMatches(severity,r.severity)&&
    (source==="All sources"||r.source===source)&&
    (!search||Object.values(r).some(v=>typeof v==="string"&&v.toLowerCase().includes(search))||
      (descriptions[r.code]??title(r.code)).toLowerCase().includes(search))&&
    (!utcAvailable||period==="All time"||r.observed_utc_ns!==null&&
      Number(BigInt(r.observed_utc_ns)/1000000n)>=Date.now()-(period==="Last hour"?3600000:86400000)));
  const newCount=pending?.records.filter(r=>!anchor.current||BigInt(r.sequence)>BigInt(anchor.current)).length??0;
  return <>
    <div className="status-banner event-status" role="status">
      <strong className={state==="READY"?"source-live":"source-stale"}>{state==="READY"?"LOGGER ONLINE":state==="LOADING"?"LOADING":"LOGGER UNAVAILABLE"}</strong>
      {status&&<span>{status.normal_count+status.critical_count} stored · {status.critical_count} critical records</span>}
      {state==="UNAVAILABLE"&&rows.length>0&&<span>Last received history · stale</span>}
      <button type="button" disabled={busy||!allowed} onClick={()=>void load("latest")}>Refresh</button>
    </div>
    {status&&(status.rejected_capacity>0||status.rejected_conflict>0||status.uncertain_writes>0)&&
      <p className="event-warning">Logger reports capacity rejection, conflict or uncertain writes. History may be incomplete.</p>}
    <div className="event-filters">{EVENT_SEVERITY_FILTERS.map(label=><button type="button" key={label} aria-pressed={eventSeverityPressed(severity,label)} onClick={()=>onSeverity(label)}>{label}</button>)}</div>
    <div className="event-search">
      <input type="search" aria-label="Search loaded events" placeholder="Search loaded events" value={query} onChange={e=>onQuery(e.target.value)}/>
      <select aria-label="Event source" value={source} onChange={e=>onSource(e.target.value)}>
        {[...new Set(["All sources",...sources,source])].map(value=><option key={value}>{value}</option>)}
      </select>
      <select aria-label="Event time period" disabled={!utcAvailable} value={utcAvailable?period:"All time"} onChange={e=>onPeriod(e.target.value)}>
        {["All time","Last hour","Last 24 hours"].map(value=><option key={value}>{value}</option>)}
      </select>
      <button type="button" disabled title="Filtered export is not implemented">Export log</button>
    </div>
    {pending&&<button type="button" className="event-new" disabled={!allowed||busy} onClick={()=>applyLatest(pending)}>
      {newCount?"New events: "+newCount+(newCount===16&&pending.next_before_sequence?"+":""):"Logger refreshed · show latest"}
    </button>}
    <div className="event-header event-columns"><span>Time</span><span>Severity</span><span>Source</span><span>Event</span></div>
    {rows.some(r=>r.observed_utc_ns===null)&&<small className="muted">Boot-relative records have no UTC timestamp{utcAvailable?" · excluded by time-period filters":""}.</small>}
    {utcAvailable&&<small className="muted">Local terminal time · ordered by ledger sequence.</small>}
    {selected.map(row=><details key={row.event_id} className="event-record" data-severity={row.severity}>
      <summary className="event-columns">
        <span>{eventTime(row)}</span><strong className="event-severity">{row.severity}</strong>
        <span>{row.source.replaceAll("_"," ")}</span>
        <span>{descriptions[row.code]??title(row.code)}{row.reason_code&&<small>{title(row.reason_code)}</small>}</span>
      </summary>
      <dl>{Object.entries({
        "Event ID":row.event_id,"Sequence":row.sequence,"Code":row.code,"Reason":row.reason_code,
        "Phase":row.phase,"Role":row.role,"Source instance":row.producer_instance,
        "Boot ID":row.boot_id,"Request ID":row.request_id,"Operation ID":row.operation_id,
        "Condition ID":row.condition_id,"Receipt SHA256":row.sha256,
      }).filter(([,v])=>v!==undefined&&v!==null).map(([name,value])=><div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
    </details>)}
    {selected.length===0&&<div className="empty-status"><Unknown>{state==="READY"?"No matching loaded events":state==="LOADING"?"Loading history":"Event source unavailable"}</Unknown></div>}
    <div className="event-footer"><small>{selected.length} of {rows.length} loaded records · search covers loaded history</small>
      {cursor&&<button type="button" disabled={busy||!allowed} onClick={()=>void load("older",cursor)}>{rows.length>=256?"Next older window":"Load older"}</button>}</div>
  </>;
}

export function EventsPanel(props:{
  activeOnly:boolean;onActiveOnly:(v:boolean)=>void;severity:readonly EventSeverity[];onSeverity:(v:EventSeverityFilter)=>void;
  query:string;onQuery:(v:string)=>void;source:string;onSource:(v:string)=>void;period:string;onPeriod:(v:string)=>void;
}){
  const {sessionState}=useDataRuntime();
  return <Card title="Application events">
    <div className="event-filters">
      <button type="button" aria-pressed={!props.activeOnly} onClick={()=>props.onActiveOnly(false)}>History</button>
      <button type="button" aria-pressed={props.activeOnly} onClick={()=>props.onActiveOnly(true)}>Active only</button>
    </div>
    {props.activeOnly?<ActiveConditions/>:<History key={sessionState.role??"none"} {...props}/>}
  </Card>;
}
