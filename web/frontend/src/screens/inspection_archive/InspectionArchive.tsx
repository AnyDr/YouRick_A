import {useLayoutEffect,useRef,useState,type Dispatch,type SetStateAction,type ReactNode} from "react";
import {StatusTray} from "../../components/navigation/StatusTray";
import {MissionBar,WorkingMenu,type TestMission} from "../main_hud/MainHUD";
import {MediaViewer} from "../media_viewer/MediaViewer";
import type {StatusTab} from "../system_status/StatusWidgets";
import sample from "../../assets/test-viewer.svg";
import {accepted,archiveTabs,cameras,completePoints,expected,folders,localMediaSize,media,missionId,objectIdentity,points,slots,type ArchiveMedia,type ArchiveTab,type ArchiveView} from "./ArchiveFixture";

type Props={onDeveloper:()=>void;onSettings:()=>void;view:ArchiveView;onView:Dispatch<SetStateAction<ArchiveView>>;positions:Record<string,number>;mission:TestMission;onMission:(m:TestMission)=>void;
  onBack:()=>void;onSetup?:()=>void;onMain:()=>void;onLighting:()=>void;onStatus:(t:StatusTab)=>void;onStartup:()=>void;onLogout?:()=>void};
const percentage=(accepted/expected*100).toFixed(1);
const statusClass=(s:string)=>"archive-state state-"+s.toLowerCase().replace(/[^a-z]/g,"");
function Panel({title,children,className=""}:{title:string;children:ReactNode;className?:string}) {
  return <section className={"system-card archive-panel "+className}><h2>{title}</h2>{children}</section>;
}
function Metric({label,value}:{label:string;value:ReactNode}) {return <div className="metric"><span>{label}</span><strong>{value}</strong></div>;}
function GridSwitch({grid,onChange}:{grid:boolean;onChange:(v:boolean)=>void}) {
  return <div className="archive-segment"><button type="button" aria-pressed={grid} onClick={()=>onChange(true)}>Grid</button><button type="button" aria-pressed={!grid} onClick={()=>onChange(false)}>List</button></div>;
}
function Thumbnail({item}:{item:ArchiveMedia}) {
  return item.available?<img src={sample} alt="" draggable={false}/>:<div className="archive-no-thumb"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M5 18l5-6 4 4 3-3 3 3M5 5l14 14"/></svg><span>No local preview</span></div>;
}
function MediaList({items,selected,grid,onSelect}:{items:ArchiveMedia[];selected:string;grid:boolean;onSelect:(id:string)=>void}) {
  return <div className={grid?"archive-media-grid":"archive-media-list"}>{items.length?items.map(m=><button type="button" key={m.id} className="archive-media" aria-pressed={m.id===selected} onClick={()=>onSelect(m.id)}>
    <Thumbnail item={m}/><div><strong>{m.name}</strong><span>{m.camera}{m.station!==null?" · "+m.station.toFixed(1)+" m":""}{m.note?" · Note":""}</span><small>{m.available?"TEST preview":"Unavailable locally"}{m.size!==null?" · "+m.size.toFixed(1)+" MB":""}</small><small>{m.date} · TEST</small></div>
  </button>):<p className="archive-empty">No matching TEST media.</p>}</div>;
}
export function InspectionArchive({view,onView,positions,mission,onMission,onBack,onSetup,onMain,onLighting,onStatus,onStartup,onLogout,onSettings,onDeveloper}:Props) {
  const [menu,setMenu]=useState(false);
  const [filters,setFilters]=useState(false);
  const [audioOpen,setAudioOpen]=useState(false);
  const [viewer,setViewer]=useState<{ids:string[];index:number;source:"files"|"inspections"|"slot"}|null>(null);
  const content=useRef<HTMLDivElement>(null);
  const key=view.tab+(view.tab==="Export"&&view.storage?":storage":"");
  const patch=(changes:Partial<ArchiveView>)=>onView(prev=>({...prev,...changes}));
  const chooseTab=(tab:ArchiveTab)=>{patch({tab,storage:tab==="Export"?view.storage:false});};
  useLayoutEffect(()=>{if(!viewer&&content.current)content.current.scrollTop=positions[key]??0;},[key,positions,viewer]);
  const sortMedia=(items:ArchiveMedia[])=>[...items].sort((a,b)=>view.sort==="newest"?b.date.localeCompare(a.date):a.date.localeCompare(b.date));
  const match=(m:ArchiveMedia,q:string)=>[m.name,m.id,m.camera,m.category,m.date,m.station?.toFixed(1),m.category==="TEST"?"TEST":objectIdentity].join(" ").toLowerCase().includes(q.trim().toLowerCase());
  const inspectionItems=sortMedia(media.filter(m=>(view.mission==="test"?m.category==="TEST":m.category!=="TEST")&&match(m,view.query)&&(view.camera==="All cameras"||m.camera===view.camera)&&(view.mediaState==="All states"||m.available===(view.mediaState==="Preview available"))));
  const fileItems=sortMedia(media.filter(m=>m.available&&(view.folder==="All media"||m.camera===view.folder||m.category===view.folder)&&match(m,view.fileQuery)));
  const selected=(items:ArchiveMedia[],id:string)=>items.find(m=>m.id===id)??items[0];
  const selectedInspection=selected(inspectionItems,view.selected),selectedFile=selected(fileItems,view.fileSelected);
  const selectedSlot=slots.find(s=>s.id===view.slot)??slots[0];
  const slotMedia=media.find(m=>m.slot===selectedSlot.id);
  const running=mission.program==="RUN";
  function openMedia(item:ArchiveMedia|undefined,items:ArchiveMedia[],source:"files"|"inspections"|"slot") {
    if(running||!item?.available)return;
    const ids=items.filter(m=>m.available).map(m=>m.id),index=ids.indexOf(item.id);
    if(index>=0)setViewer({ids,index,source});
  }
  if(viewer){
    const item=media.find(m=>m.id===viewer.ids[viewer.index]);
    if(item&&item.available)return <MediaViewer media={{id:item.id,kind:"photo",src:sample,width:2400,height:1800,label:"TEST · "+item.name+" · illustrative image"}}
      onClose={()=>{if(viewer.source==="files")patch({fileSelected:item.id});else if(viewer.source==="inspections")patch({selected:item.id});setViewer(null);}}
      onPrevious={viewer.index>0?()=>setViewer({...viewer,index:viewer.index-1}):undefined} onNext={viewer.index<viewer.ids.length-1?()=>setViewer({...viewer,index:viewer.index+1}):undefined}/>;
  }
  function toggle(id:string){patch({expanded:view.expanded.includes(id)?view.expanded.filter(x=>x!==id):[...view.expanded,id]});}
  const treeBranch=(id:string,label:string,children:ReactNode)=><div className="archive-branch"><button type="button" aria-expanded={view.expanded.includes(id)} onClick={()=>toggle(id)}><span className="archive-chevron">{view.expanded.includes(id)?"⌄":"›"}</span>{label}</button>{view.expanded.includes(id)&&<div className="archive-children">{children}</div>}</div>;
  const folderButton=(f:string)=><button key={f} type="button" className="archive-tree-leaf" aria-pressed={f===view.folder} onClick={()=>patch({folder:f,fileSelected:""})}>{f}</button>;
  const slotRows=points.filter(p=>!view.incomplete||slots.some(s=>s.point===p.id&&s.status!=="Accepted"&&s.status!=="N/A"));
  return <main className={"working-screen archive-screen"+(running&&audioOpen?" audio-running":"")}>
    <StatusTray onAudioOpenChange={setAudioOpen} onStatus={onStatus} onMenu={()=>setMenu(true)}/>
    <div className="archive-header"><h1>Inspection Archive</h1><button type="button" className="lighting-back" onClick={onBack}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19 12H5m7-7-7 7 7 7"/></svg>Back</button></div>
    <nav className="system-tabs archive-tabs" aria-label="Archive tabs">{archiveTabs.map(t=><button key={t} type="button" aria-current={view.tab===t?"page":undefined} onClick={()=>chooseTab(t)}>{t}</button>)}</nav>
    {running&&<div className={"archive-run"+(audioOpen?" audio-open":"")}><MissionBar mission={mission} onChange={onMission} blocked allowPause compact/><span>Pause TEST program before opening Viewer.</span></div>}
    <div className="archive-scroll" ref={content} onScroll={e=>{positions[key]=e.currentTarget.scrollTop;}}>
      {view.tab==="Inspections"&&<>
        <div className="archive-toolbar"><input aria-label="Search inspections" placeholder="Search farm, turbine, serial, station…" value={view.query} onChange={e=>patch({query:e.target.value})}/><button type="button" aria-expanded={filters} onClick={()=>setFilters(v=>!v)}>Filters</button></div>
        {filters&&<div className="archive-toolbar archive-filters"><select aria-label="Camera" value={view.camera} onChange={e=>patch({camera:e.target.value})}>{["All cameras",...cameras,"Remote"].map(x=><option key={x}>{x}</option>)}</select><select aria-label="Media state" value={view.mediaState} onChange={e=>patch({mediaState:e.target.value})}>{["All states","Preview available","Unavailable"].map(x=><option key={x}>{x}</option>)}</select><select aria-label="Sort order" value={view.sort} onChange={e=>patch({sort:e.target.value as ArchiveView["sort"]})}><option value="newest">Newest first</option><option value="oldest">Oldest first</option></select><button type="button" onClick={()=>patch({query:"",camera:"All cameras",mediaState:"All states",sort:"newest"})}>Reset</button></div>}
        <div className="archive-split">
          <Panel title="Objects / Missions" className="archive-tree">{treeBranch("farm","ARKONA",treeBranch("turbine","WTG014 · Turbine 014",treeBranch("campaign","08 Dec 2026 · Campaign",treeBranch("blade","Blade A · SN782341",treeBranch("chamber","Chamber 1",<button type="button" className="archive-tree-leaf" aria-pressed={view.mission==="inspection"} onClick={()=>patch({mission:"inspection",selected:""})}>{missionId}</button>)))))}<button type="button" className="archive-tree-leaf" aria-pressed={view.mission==="test"} onClick={()=>patch({mission:"test",selected:""})}>Test captures</button></Panel>
          <div className="archive-stack">
            <Panel title={view.mission==="inspection"?missionId+" · 08 Dec 2026":"Test captures"}>{view.mission==="inspection"?<div className="archive-summary">
              <Metric label="Inspector / Status" value="AN / Finished · TEST"/><Metric label="Capture completeness" value={accepted+" / "+expected+" · "+percentage+"%"}/><Metric label="Documentation" value="Incomplete · TEST"/><Metric label="Photo records / Videos" value={media.filter(m=>m.category!=="TEST").length+" / 0"}/><Metric label="Local sample total" value={localMediaSize.toFixed(1)+" MB"}/><Metric label="Export" value="Not exported · TEST"/>
            </div>:<p className="muted">Separate illustrative media category. No inspection or export record.</p>}</Panel>
            <Panel title={view.mission==="inspection"?"Media · Robot + Tablet":"TEST media"}><div className="archive-panel-tools"><small>{inspectionItems.length} sample records</small><GridSwitch grid={view.grid} onChange={v=>patch({grid:v})}/></div>
              <MediaList items={inspectionItems} selected={selectedInspection?.id??""} grid={view.grid} onSelect={id=>patch({selected:id})}/>
              {selectedInspection&&<div className="archive-media-details"><Metric label="Frame / Media ID" value={selectedInspection.id}/><Metric label="Station / angle" value={(selectedInspection.station?.toFixed(1)??"—")+" m / —°"}/><Metric label="Source / validity" value="Illustrative fixture"/><Metric label="Hash / receipt" value="— / —"/></div>}
              <div className="archive-actions"><button type="button" disabled={running||!selectedInspection?.available} onClick={()=>openMedia(selectedInspection,inspectionItems,"inspections")}>Open media</button><button type="button" disabled={view.mission==="test"} onClick={()=>chooseTab("Completeness")}>Completeness</button><button type="button" disabled={view.mission==="test"} onClick={()=>patch({tab:"Export",storage:false})}>Export</button></div>
            </Panel>
          </div>
        </div>
      </>}
      {view.mission==="test"&&(view.tab==="Completeness"||view.tab==="Export")&&<Panel title="No inspection selected"><p className="muted">Test captures are not linked to an inspection mission.</p><button type="button" onClick={()=>patch({mission:"inspection",tab:"Inspections",storage:false})}>Select inspection</button></Panel>}
      {view.mission==="inspection"&&view.tab==="Completeness"&&<div className="archive-stack">
        <Panel title={missionId+" · Capture completeness"}><div className="archive-progress"><strong>{percentage}%</strong><div><div className="gauge-track"><div style={{width:percentage+"%"}}/></div><span>{accepted} / {expected} accepted · {completePoints} / {points.length} complete points</span></div></div><div className="archive-stats">{(["Missing","Failed","Pending","N/A"] as const).map(s=><span key={s} className={statusClass(s)}>{s} {slots.filter(x=>x.status===s).length}</span>)}</div><Metric label="Documentation" value="Incomplete · TEST"/><label className="archive-check"><input type="checkbox" checked={view.incomplete} onChange={e=>patch({incomplete:e.target.checked})}/>Incomplete only</label></Panel>
        <div className="archive-completeness"><Panel title="Capture points" className="archive-matrix"><div className="archive-table-wrap"><table><thead><tr><th>Blade Station</th>{cameras.map(c=><th key={c}>{c}</th>)}</tr></thead><tbody>{slotRows.map(p=><tr key={p.id}><th>{p.id} · {p.station.toFixed(1)} m</th>{slots.filter(s=>s.point===p.id).map(s=><td key={s.id}><button type="button" className={statusClass(s.status)} aria-pressed={selectedSlot.id===s.id} onClick={()=>{patch({slot:s.id});const item=media.find(m=>m.slot===s.id);if(s.status==="Accepted"&&item?.available&&!running)openMedia(item,[item],"slot");}}>{s.status==="Accepted"?"OK":s.status}</button></td>)}</tr>)}</tbody></table></div></Panel>
          <Panel title="Slot details"><Metric label="Point / Camera" value={selectedSlot.point+" / "+selectedSlot.camera}/><Metric label="Status" value={<span className={statusClass(selectedSlot.status)}>{selectedSlot.status}</span>}/><Metric label="Planned station" value={selectedSlot.station.toFixed(1)+" m · TEST"}/><Metric label="Actual station / Angle" value="— / —"/><Metric label="Attempt history" value="Unavailable"/><button type="button" disabled={running||!slotMedia?.available} onClick={()=>openMedia(slotMedia,slotMedia?[slotMedia]:[],"slot")}>Open media</button></Panel>
        </div>
      </div>}
      {view.tab==="Files"&&<div className="archive-stack">
        <div className="archive-toolbar"><span className="archive-path">Inspection media / {view.folder==="TEST"?"TEST":view.folder==="All media"?"All":("ARKONA / WTG014 / "+view.folder)}</span><input aria-label="Search files" placeholder="Search files" value={view.fileQuery} onChange={e=>patch({fileQuery:e.target.value})}/><GridSwitch grid={view.fileGrid} onChange={v=>patch({fileGrid:v})}/></div>
        <div className="archive-split"><Panel title="Folders" className="archive-tree">{treeBranch("files-root","Inspection media",<>{folderButton("All media")}{treeBranch("files-farm","ARKONA",treeBranch("files-turbine","WTG014",folders.filter(f=>f!=="All media"&&f!=="TEST").map(folderButton)))}{folderButton("TEST")}</>)}</Panel>
          <Panel title={view.folder+" · "+fileItems.length+" sample files"}><div className="archive-panel-tools"><small>Read-only TEST fixtures</small><select aria-label="File sort" value={view.sort} onChange={e=>patch({sort:e.target.value as ArchiveView["sort"]})}><option value="newest">Newest first</option><option value="oldest">Oldest first</option></select></div><MediaList items={fileItems} selected={selectedFile?.id??""} grid={view.fileGrid} onSelect={id=>patch({fileSelected:id})}/><div className="archive-actions"><button type="button" disabled={running||!selectedFile} onClick={()=>openMedia(selectedFile,fileItems,"files")}>Open</button></div></Panel>
        </div>
      </div>}
      {view.mission==="inspection"&&view.tab==="Export"&&!view.storage&&<div className="archive-stack">
        <div className="archive-export-grid">
          <Panel title="Selection"><label className="archive-field">Scope<select value={view.scope} onChange={e=>patch({scope:e.target.value})}>{["Mission","Blade","Campaign","Turbine","All pending"].map(x=><option key={x}>{x}</option>)}</select></label><Metric label="Selected object" value={view.scope==="Mission"?missionId:"ARKONA · TEST"}/><Metric label="Manifest revision" value="—"/><Metric label="Originals / ID photos" value="— / —"/><Metric label="Total material" value="—"/><Metric label="Local state" value="Unavailable"/></Panel>
          <Panel title="Destination"><label className="archive-field">Transport<select value={view.transport} onChange={e=>patch({transport:e.target.value})}>{["USB3 → GbE","External USB3 SSD","Wi-Fi","Server Sync"].map(x=><option key={x}>{x}</option>)}</select></label><Metric label="Receiver" value="—"/><Metric label="Identity / Available space" value="— / —"/><Metric label="Receipt" value="—"/><Metric label="Job state" value="Unavailable"/><div className="archive-actions"><button type="button" disabled>Start export</button><button type="button" disabled>Sync to Server</button></div></Panel>
        </div>
        <Panel title="Export progress">{["Transferred","Verified"].map(x=><div key={x} className="archive-export-progress"><div><span>{x}</span><strong>— / —</strong></div><div className="gauge-track gauge-unknown"/></div>)}<Metric label="Rate / ETA" value="— / —"/><div className="archive-actions"><button type="button" disabled>Pause</button><button type="button" disabled>Cancel</button><button type="button" disabled>Retry / Resume</button><button type="button" onClick={()=>patch({storage:true})}>Storage Management</button></div></Panel>
      </div>}
      {view.mission==="inspection"&&view.tab==="Export"&&view.storage&&<div className="archive-stack">
        <Panel title="Storage Management · NVMe data partition"><div className="archive-panel-tools"><strong>Actual capacity unknown</strong><small>Illustrative distribution · TEST</small></div><div className="archive-storage-bar">{[{label:"Verified",size:225},{label:"Pending",size:365},{label:"Other",size:30},{label:"Free",size:200}].map(s=><span key={s.label} className={"storage-"+s.label.toLowerCase()} style={{width:s.size/820*100+"%"}} aria-label={s.label+" "+s.size+" GiB"}/>)}</div><div className="archive-storage-legend">{[{label:"Verified",size:225},{label:"Pending",size:365},{label:"Other",size:30},{label:"Free",size:200}].map(s=><span key={s.label}><i className={"storage-"+s.label.toLowerCase()}/>{s.label} {s.size} GiB</span>)}</div><Metric label="Sample used / total" value="620 / 820 GiB · 75.6%"/><Metric label="Actual reclaimable space" value="—"/></Panel>
        <Panel title="Eligible original media"><div className="archive-empty">No verified deletion eligibility available.<small>Current revision and retained external copy must be confirmed before cleanup.</small></div><div className="archive-actions"><button type="button" onClick={()=>patch({storage:false})}>Back to Export</button><button type="button" disabled>Selective Cleanup</button><button type="button" disabled>Clean All Verified</button></div></Panel>
      </div>}
    </div>
    <footer className="system-footer"><span>YORIK-A · HUD-06 · TEST fixtures</span><span>No catalogue, filesystem or export operations</span></footer>
    {menu&&<WorkingMenu current="archive" onDeveloper={()=>{setMenu(false);onDeveloper();}} onSettings={()=>{setMenu(false);onSettings();}} onClose={()=>setMenu(false)} onArchive={()=>setMenu(false)} onSetup={onSetup} onMain={onMain} onLighting={onLighting} onStatus={()=>onStatus("Overview")} onStartup={onStartup} onLogout={onLogout}/>}
  </main>;
}
