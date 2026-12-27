import {useEffect,useLayoutEffect,useRef,useState,type Dispatch,type SetStateAction,type ReactNode} from "react";
import {StatusTray} from "../../components/navigation/StatusTray";
import {MissionBar,WorkingMenu,type ProgramView} from "../main_hud/MainHUD";
import {MediaViewer} from "../media_viewer/MediaViewer";
import type {StatusTab} from "../system_status/StatusWidgets";
import {useDataRuntime,useLiveGroup} from "../../store/DataRuntimeProvider";
import {archiveTabs,exportScopes,exportTransports,archiveCapacity,ARCHIVE_CAPACITY_IDS,type ArchiveView} from "./ArchiveFixture";

type Props={onDeveloper:()=>void;onSettings:()=>void;view:ArchiveView;onView:Dispatch<SetStateAction<ArchiveView>>;positions:Record<string,number>;mission:ProgramView;onMission:(m:ProgramView)=>void;
  onBack:()=>void;onSetup?:()=>void;onMain:()=>void;onLighting:()=>void;onStatus:(t:StatusTab)=>void;onStartup:()=>void;onLogout?:()=>void};
type Entry={media_id:string;frame_id:string;camera_id:string;date:string;committed_ns:string;bytes:number;availability:string};
type Page={items:Entry[];next_cursor:string|null};
const id=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
function validPage(value:Page){
  return value&&Array.isArray(value.items)&&value.items.length<=16&&value.items.every(x=>id.test(x.media_id)&&id.test(x.frame_id)&&/^CAM0[1-5]$/.test(x.camera_id)&&/^\d{4}-\d{2}-\d{2}$/.test(x.date)&&Number.isSafeInteger(x.bytes)&&x.bytes>0&&/^\d{1,19}$/.test(x.committed_ns))&&
    (value.next_cursor===null||typeof value.next_cursor==="string"&&value.items.length>0&&value.next_cursor===value.items.at(-1)!.committed_ns+":"+value.items.at(-1)!.media_id);
}

function Panel({title,children,className=""}:{title:string;children:ReactNode;className?:string}) {
  return <section className={"system-card archive-panel "+className}><h2>{title}</h2>{children}</section>;
}
function Metric({label,value="—"}:{label:string;value?:ReactNode}) {
  return <div className="metric"><span>{label}</span><strong>{value}</strong></div>;
}
function Completeness() {
  return <div className="archive-stack">
    <Panel title="Capture completeness">
      <div className="archive-progress"><strong className="archive-unknown">—%</strong><div><div className="gauge-track gauge-unknown"/><span>— / — accepted · — / — complete points</span></div></div>
      <div className="archive-stats">{["Missing","Failed","Pending","N/A"].map(label=><span key={label} className="archive-state state-unknown">{label} —</span>)}</div>
      <Metric label="Documentation completeness"/>
      <label className="archive-check"><input type="checkbox" disabled/>Incomplete only</label>
    </Panel>
    <div className="archive-completeness">
      <Panel title="Capture points" className="archive-matrix"><div className="archive-table-wrap"><table><thead><tr><th>Blade Station</th>{["CAM01","CAM02","CAM03","CAM04","CAM05"].map(cam=><th key={cam}>{cam}</th>)}</tr></thead><tbody><tr><td colSpan={6}><p className="archive-empty">No commissioned Mission capture plan. TEST captures do not count toward inspection completeness.</p></td></tr></tbody></table></div></Panel>
      <Panel title="Slot details">{["Point / Camera","Status","Planned station","Actual station / Angle","Attempt history"].map(label=><Metric key={label} label={label}/>)}<div className="archive-actions"><button type="button" disabled>Open media</button></div></Panel>
    </div>
  </div>;
}
function ArchiveExport({view,patch,allowed}:{view:ArchiveView;patch:(v:Partial<ArchiveView>)=>void;allowed:boolean}) {
  const capacityView=useLiveGroup(ARCHIVE_CAPACITY_IDS,allowed&&view.storage);
  const c=archiveCapacity(capacityView.records[ARCHIVE_CAPACITY_IDS[0]],allowed&&capacityView.status==="READY");
  const gib=(value:number|undefined)=>value===undefined?"—":(value/1073741824).toFixed(2)+" GiB";
  if(view.storage)return <div className="archive-stack">
    <Panel title="Storage Management · NVMe working volume">
      <div className="archive-panel-tools"><strong>{c?c.pressure:"Capacity unavailable"}</strong><small>{c?"LIVE · Storage Service":"—"}</small></div>
      {c?<><div className="archive-storage-bar" role="img" aria-label="Working volume used and available"><span className="storage-other" style={{width:c.used/c.total*100+"%"}}/><span className="storage-free" style={{width:c.free/c.total*100+"%"}}/></div>
      <div className="archive-storage-legend"><span><i className="storage-other"/>Used {gib(c.used)}</span><span><i className="storage-free"/>Free {gib(c.free)}</span></div></>:<div className="gauge-track gauge-unknown"/>}
      <div className="archive-summary"><Metric label="Used / Total" value={c?gib(c.used)+" / "+gib(c.total):"— / —"}/><Metric label="Free" value={gib(c?.free)}/><Metric label="Reserved operations" value={gib(c?.reserved)}/><Metric label="Admissible" value={gib(c?.admissible)}/><Metric label="Verified originals"/><Metric label="Pending export"/><Metric label="Other material"/><Metric label="Reclaimable"/></div>
    </Panel>
    <Panel title="Eligible original media"><p className="muted">No current verified external-copy evidence. Original deletion is not available.</p><div className="archive-actions"><button type="button" onClick={()=>patch({storage:false})}>Back to Export</button><button type="button" disabled>Selective Cleanup</button><button type="button" disabled>Clean All Verified</button></div></Panel>
  </div>;
  return <div className="archive-stack">
    <div className="archive-export-grid">
      <Panel title="Selection"><label className="archive-field">Scope<select value={view.scope} disabled={!allowed} onChange={e=>patch({scope:e.target.value as ArchiveView["scope"]})}>{exportScopes.map(scope=><option key={scope}>{scope}</option>)}</select></label>
        {["Selected object","Manifest revision","Originals / ID photos","Total material","Local state"].map(label=><Metric key={label} label={label}/>)}</Panel>
      <Panel title="Destination"><label className="archive-field">Transport<select value={view.transport} disabled={!allowed} onChange={e=>patch({transport:e.target.value as ArchiveView["transport"]})}>{exportTransports.map(transport=><option key={transport}>{transport}</option>)}</select></label>
        {["Receiver","Identity / Available space","Receipt","Job state"].map(label=><Metric key={label} label={label}/>)}<div className="archive-actions"><button type="button" disabled>Start export</button><button type="button" disabled>Sync to Server</button></div></Panel>
    </div>
    <Panel title="Export progress">{["Transferred","Verified"].map(label=><div key={label} className="archive-export-progress"><div><span>{label}</span><strong>— / —</strong></div><div className="gauge-track gauge-unknown"/></div>)}<Metric label="Rate / ETA"/><p className="muted">Export service not commissioned.</p><div className="archive-actions"><button type="button" disabled>Pause</button><button type="button" disabled>Cancel</button><button type="button" disabled>Retry / Resume</button><button type="button" onClick={()=>patch({storage:true})}>Storage Management</button></div></Panel>
  </div>;
}

export function InspectionArchive({view,onView,positions,mission,onMission,onBack,onSetup,onMain,onLighting,onStatus,onStartup,onLogout,onSettings,onDeveloper}:Props) {
  const {sessionState}=useDataRuntime();
  const allowed=sessionState.workAllowed&&(sessionState.role==="INSPECTOR"||sessionState.role==="DEVELOPER");
  const [menu,setMenu]=useState(false),[audioOpen,setAudioOpen]=useState(false);
  const [page,setPage]=useState<Page|null>(null),[error,setError]=useState(false),[refresh,setRefresh]=useState(0);
  const [cursors,setCursors]=useState<string[]>([""]);
  const [viewer,setViewer]=useState<string|null>(null);
  const [folder,setFolder]=useState("TEST");
  const [expanded,setExpanded]=useState<string[]>(["TEST","demo","farm","turbine","campaign","blade","chamber"]);
  const branch=(key:string,label:string,children:ReactNode)=><div className="archive-branch"><button type="button" aria-expanded={expanded.includes(key)} onClick={()=>setExpanded(old=>old.includes(key)?old.filter(x=>x!==key):[...old,key])}><span className="archive-chevron">{expanded.includes(key)?"⌄":"›"}</span>{label}</button>{expanded.includes(key)&&<div className="archive-children">{children}</div>}</div>;
  const leaf=(key:string,label:string)=><button type="button" className="archive-tree-leaf" aria-pressed={folder===key} onClick={()=>setFolder(key)}>{label}</button>;
  const choosePage=(next:string[])=>{setFolder(prev=>prev.startsWith("TEST")?"TEST":prev);setExpanded(prev=>prev.filter(key=>!key.startsWith("TEST/")));setCursors(next);};
  const content=useRef<HTMLDivElement>(null);
  const running=mission.program==="RUN";
  const listing=view.tab==="Inspections"||view.tab==="Files";
  const cursor=cursors.at(-1)??"";
  useEffect(()=>{
    setPage(null);setError(false);setViewer(null);
    if(!allowed||!listing)return;
    const controller=new AbortController();
    void fetch("/api/v1/media/diagnostic?cursor="+encodeURIComponent(cursor),{credentials:"same-origin",cache:"no-store",signal:controller.signal})
      .then(async r=>{if(!r.ok)throw Error("Archive unavailable");const v=await r.json() as Page;if(!validPage(v))throw Error("Invalid archive page");if(!controller.signal.aborted)setPage(v);})
      .catch(()=>{if(!controller.signal.aborted)setError(true);});
    return ()=>controller.abort();
  },[allowed,sessionState.role,listing,cursor,refresh]);
  useLayoutEffect(()=>{if(!viewer&&content.current)content.current.scrollTop=positions[view.tab]??0;},[view.tab,positions,viewer,page]);
  const items=allowed?page?.items??[]:[];
  const demo=folder.startsWith("DEMO");
  const days=[...new Set(items.map(x=>x.date))];
  const cameraIds=(day:string)=>[...new Set(items.filter(x=>x.date===day).map(x=>x.camera_id))].sort();
  const visible=demo?[]:items.filter(x=>folder==="TEST"||folder==="TEST/"+x.date||folder==="TEST/"+x.date+"/"+x.camera_id);
  const readable=visible.filter(x=>x.availability==="VERIFIED");
  const index=readable.findIndex(x=>x.media_id===viewer);
  const item=readable[index];
  if(allowed&&!running&&item)return <MediaViewer readOnly media={{id:item.media_id,kind:"photo",src:"/api/v1/media/"+item.media_id+"/playback",width:4608,height:2592,label:item.camera_id+" · TEST · "+item.date}}
    onClose={()=>setViewer(null)} onPrevious={index>0?()=>setViewer(readable[index-1].media_id):undefined}
    onNext={index+1<readable.length?()=>setViewer(readable[index+1].media_id):undefined}/>;
  const grid=view.fileGrid;
  return <main className={"working-screen archive-screen"+(running&&audioOpen?" audio-running":"")}>
    <StatusTray onAudioOpenChange={setAudioOpen} onStatus={onStatus} onMenu={()=>setMenu(true)}/>
    <div className="archive-header"><h1>Inspection Archive</h1><button type="button" className="lighting-back" onClick={onBack}>Back</button></div>
    <nav className="system-tabs archive-tabs" aria-label="Archive tabs">{archiveTabs.map(t=><button key={t} type="button" aria-current={view.tab===t?"page":undefined} onClick={()=>{choosePage([""]);onView(prev=>({...prev,tab:t,storage:t==="Export"?prev.storage:false}));}}>{t}</button>)}</nav>
    {running&&<div className={"archive-run"+(audioOpen?" audio-open":"")}><MissionBar mission={mission} onChange={onMission} blocked allowPause compact/><span>Pause program before opening media.</span></div>}
    <div className="archive-scroll" ref={content} onScroll={e=>{positions[view.tab]=e.currentTarget.scrollTop;}}>
      {listing?<div className="archive-split">
        <section className="system-card archive-panel archive-tree">
          <h2>{view.tab==="Inspections"?"Objects / Missions":"Folders"}</h2>
          {branch("demo","Inspection media · DEMO",branch("farm","ARKONA",branch("turbine","WTG014 · Turbine 014",
            branch("campaign","08 Dec 2026 · Campaign",branch("blade","Blade A · SN782341",branch("chamber","Chamber 1",
              <>{leaf("DEMO/M-014-A-01","M-014-A-01")}
              {branch("demo-files","Media",<>{["CAM01","CAM02","CAM03","CAM04","Identification"].map(cam=><div key={cam}>{leaf("DEMO/"+cam,cam)}</div>)}</>)}</>
            ))))))}
          {branch("TEST","TEST · Diagnostic captures",<>{leaf("TEST","All diagnostic captures")}{days.map(day=><div key={day}>
            {branch("TEST/"+day,day,<>{leaf("TEST/"+day,"All cameras")}{cameraIds(day).map(cam=><div key={cam}>{leaf("TEST/"+day+"/"+cam,cam)}</div>)}</>)}
          </div>)}</>)}
        </section>
        <section className="system-card archive-panel">
          <h2>{demo?"Inspection media · DEMO":folder}</h2>
          {demo?<><p className="muted">Illustrative project structure · no commissioned Mission or stored project media.</p>
            <div className="archive-summary"><div className="metric"><span>Wind farm</span><strong>ARKONA</strong></div><div className="metric"><span>Turbine</span><strong>WTG014</strong></div><div className="metric"><span>Blade</span><strong>A · SN782341</strong></div><div className="metric"><span>Chamber</span><strong>1</strong></div><div className="metric"><span>Mission</span><strong>M-014-A-01</strong></div><div className="metric"><span>Folder</span><strong>{folder.split("/").at(-1)}</strong></div></div></>:<>
          <div className="archive-panel-tools">
            <div className="archive-segment"><button type="button" aria-pressed={grid} onClick={()=>onView(p=>({...p,fileGrid:true}))}>Grid</button><button type="button" aria-pressed={!grid} onClick={()=>onView(p=>({...p,fileGrid:false}))}>List</button></div>
            <button type="button" disabled={!allowed} onClick={()=>{choosePage([""]);setRefresh(n=>n+1);}}>Refresh</button>
          </div>
          {!allowed?<p className="archive-empty">Archive access unavailable.</p>:error?<p role="alert">Storage catalogue unavailable. Retry with Refresh.</p>:!page?<p role="status">Reading Storage catalogue…</p>:!visible.length?<p>No saved diagnostic captures in this folder.</p>:<>
            {[...new Set(visible.map(x=>x.date))].map(day=><div key={day}>{folder==="TEST"&&<h3>{day} (UTC)</h3>}
              {[...new Set(visible.filter(x=>x.date===day).map(x=>x.camera_id))].sort().map(cam=><div key={cam}>{folder!=="TEST/"+day+"/"+cam&&<h4>{cam}</h4>}
                <div className={grid?"archive-media-grid":"archive-media-list"}>{visible.filter(x=>x.date===day&&x.camera_id===cam).map(x=><button type="button" className="archive-media" key={x.media_id} disabled={running||x.availability!=="VERIFIED"} onClick={()=>setViewer(x.media_id)}>
                  <div><strong>{new Date(Number(BigInt(x.committed_ns)/1000000n)).toISOString().slice(11,23)} UTC</strong><span>DNG + metadata · {(x.bytes/1048576).toFixed(1)} MiB</span><small>{x.availability} · {x.frame_id}</small></div>
                </button>)}</div></div>)}</div>)}
          </>}
          {page&&<div className="archive-actions"><button type="button" disabled={cursors.length===1} onClick={()=>choosePage(cursors.slice(0,-1))}>Previous page</button><button type="button" disabled={!page.next_cursor} onClick={()=>{if(page.next_cursor)choosePage([...cursors.slice(-127),page.next_cursor]);}}>Next page</button></div>}
          </>}
        </section>
      </div>:view.tab==="Completeness"?<Completeness/>:<ArchiveExport view={view} patch={v=>onView(prev=>({...prev,...v}))} allowed={allowed}/>}
    </div>
    <footer className="system-footer"><span>YORIK-A · HUD-06</span><span>Storage catalogue · TEST · Read only</span></footer>
    {menu&&<WorkingMenu current="archive" onDeveloper={()=>{setMenu(false);onDeveloper();}} onSettings={()=>{setMenu(false);onSettings();}} onClose={()=>setMenu(false)} onArchive={()=>setMenu(false)} onSetup={onSetup} onMain={onMain} onLighting={onLighting} onStatus={()=>onStatus("Overview")} onStartup={onStartup} onLogout={onLogout}/>}
  </main>;
}
