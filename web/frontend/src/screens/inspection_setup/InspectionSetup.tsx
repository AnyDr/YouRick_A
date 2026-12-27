import { useEffect, useState, type Dispatch, type SetStateAction } from "react";
import { StatusTray } from "../../components/navigation/StatusTray";
import { WorkingMenu } from "../main_hud/MainHUD";
import type { StatusTab } from "../system_status/StatusWidgets";

type Blade = "A"|"B"|"C";
type Chamber = "CH1"|"CH2"|"CH3"|"CH4";
type TextField = "farm"|"number"|"name"|"turbineType"|"bladeType"|"serial"|"operator"|"notes";
export type SetupDraft = Record<TextField,string> & { date:string; blade:Blade|null; chamber:Chamber|null };
function terminalDate() {
  const d=new Date();return [d.getFullYear(),String(d.getMonth()+1).padStart(2,"0"),String(d.getDate()).padStart(2,"0")].join("-");
}
export function blankSetup():SetupDraft {
  return {date:terminalDate(),farm:"",number:"",name:"",turbineType:"",bladeType:"",serial:"",blade:null,chamber:null,operator:"",notes:""};
}
const fields: {key:TextField;label:string;critical:boolean}[] = [
  {key:"farm",label:"Wind Farm",critical:true},{key:"number",label:"Turbine Number",critical:true},
  {key:"turbineType",label:"Turbine Type",critical:false},
  {key:"bladeType",label:"Rotor Blade Type",critical:false},{key:"serial",label:"Blade Serial Number",critical:true}
];
const chambers = {CH1:"LE",CH2:"BWC2",CH3:"BWC3",CH4:"TE"} as const;
const photos=[{name:"Turbine ID",required:1},{name:"Blade S/N",required:1},{name:"Root photos",required:6}];
export function missingFields(draft:SetupDraft) {
  const critical=[...(!draft.date?["Inspection Date"]:[]),...fields.filter(f=>f.critical&&!draft[f.key].trim()).map(f=>f.label),
    ...(!draft.blade?["Blade Position"]:[]),...(!draft.chamber?["Chamber"]:[]),...(!draft.operator.trim()?["Operator"]:[]),
    ...photos.map(p=>p.name+" · "+p.required+" required, saved count unavailable")];
  const noncritical=fields.filter(f=>!f.critical&&!draft[f.key].trim()).map(f=>f.label);
  return {critical,noncritical};
}
type Destination="main"|"lighting";
type Dialog="clear"|"omissions"|"critical"|"change-object"|null;
type Props={onDeveloper:()=>void;onSettings:()=>void;onArchive:()=>void;initialDestination?:Destination;onIntentConsumed?:()=>void;draft:SetupDraft;onDraft:Dispatch<SetStateAction<SetupDraft>>;onContinue:(draft:SetupDraft,destination:Destination)=>void;
  onStatus:(tab:StatusTab)=>void;onStartup:()=>void;onLogout?:()=>void};
export function InspectionSetup({initialDestination,onIntentConsumed,draft,onDraft,onContinue,onStatus,onStartup,onLogout,onArchive,onSettings,onDeveloper}:Props) {
  const [dialog,setDialog]=useState<Dialog>(initialDestination?"omissions":null);
  const [menu,setMenu]=useState(false);
  const [destination,setDestination]=useState<Destination>(initialDestination??"main");
  const [pendingBlade,setPendingBlade]=useState<{blade:Blade;chamber:Chamber|null}|null>(null);
  const [focused,setFocused]=useState(false);
  const missing=missingFields(draft);
  useEffect(()=>{if(initialDestination)onIntentConsumed?.();},[initialDestination,onIntentConsumed]);
  function setField(key:TextField|"date",value:string) {
    onDraft(prev=>({...prev,[key]:value,
      // Identity for a different turbine may not silently inherit another blade's serial/selection.
      ...((key==="farm"||key==="number"||key==="name")&&value!==prev[key]?{serial:"",blade:null,chamber:null}:{})}));
  }
  function select(blade:Blade,chamber:Chamber|null) {
    if(draft.blade&&draft.blade!==blade&&draft.serial.trim()){setPendingBlade({blade,chamber});setDialog("change-object");return;}
    onDraft(prev=>({...prev,blade,chamber,...(prev.blade!==null&&prev.blade!==blade?{serial:""}:{})}));
  }
  function requestContinue(target:Destination) {
    setMenu(false);setDestination(target);
    if(missing.critical.length||missing.noncritical.length)setDialog("omissions");
    else onContinue({...draft},target);
  }
  function close(){setDialog(null);setPendingBlade(null);}
  const editing=focused;
  return <main className="setup-screen working-screen">
    <StatusTray onStatus={t=>{setMenu(false);close();onStatus(t);}} onMenu={()=>{close();setMenu(true);}}/>
    <header className="setup-heading"><h1>Inspection Setup</h1><span className="preview-tag">TEST · LOCAL DRAFT</span></header>
    <div className="setup-content" onPointerDown={e=>{if(e.target instanceof Element&&!e.target.closest("input,textarea,label,button,select")&&(document.activeElement instanceof HTMLInputElement||document.activeElement instanceof HTMLTextAreaElement))document.activeElement.blur();}} onFocus={e=>{if(e.target instanceof HTMLInputElement||e.target instanceof HTMLTextAreaElement)setFocused(true);}}
      onBlur={e=>{if(e.target instanceof HTMLInputElement||e.target instanceof HTMLTextAreaElement)setFocused(false);}}>
      <div className="setup-date">
        <label className="setup-field"><span>Inspection date <b className="critical-mark">*</b></span><input type="date" value={draft.date} onChange={e=>setField("date",e.target.value)}/></label>
        <label className="setup-field"><span>Operator <b className="critical-mark">*</b></span><input value={draft.operator} onChange={e=>setField("operator",e.target.value)} placeholder="Name or initials" maxLength={200}/></label>
      </div>
      <div className="setup-columns">
        <section className="setup-panel setup-identity"><h2>Turbine &amp; blade <small>* Critical</small></h2>
          {fields.map(f=><label key={f.key} className="setup-field"><span>{f.label} {f.critical&&<b className="critical-mark">*</b>}</span>
            <input type="text" value={draft[f.key]} onChange={e=>setField(f.key,e.target.value)} placeholder="—" autoComplete="off" maxLength={200}/></label>)}
        </section>
        <div className="setup-right">
          <section className="setup-panel"><h2>Blade &amp; chamber <b className="critical-mark">*</b><small>— / — complete</small></h2>
            <label className="setup-blade-select"><span>Blade position</span><select value={draft.blade??""} onChange={e=>{const blade=e.target.value;if((blade==="A"||blade==="B"||blade==="C")&&blade!==draft.blade)select(blade,null);}}>
              <option value="" disabled>Select blade</option>{(["A","B","C"] as const).map(blade=><option key={blade} value={blade}>{blade}</option>)}
            </select></label>
            <div className="chamber-grid" aria-label="Blade chambers">
              {(Object.keys(chambers) as Chamber[]).map(chamber=><button type="button" key={chamber} disabled={!draft.blade} aria-label={chambers[chamber]+" · progress unknown"} aria-pressed={draft.chamber===chamber}
                className={draft.chamber===chamber?"cell-selected":""} onClick={()=>{if(draft.blade)select(draft.blade,chamber);}}><strong>{chambers[chamber]}</strong><small>?</small></button>)}
            </div><small className="setup-unknown">? Unknown · catalogue not connected</small>
          </section>
          <section className="setup-panel"><h2>Identification photos <b className="critical-mark">*</b></h2>
            <div className="identification-photos">{photos.map(p=><button key={p.name} type="button" disabled title="Photo transfer and storage not implemented"><svg viewBox="0 0 32 32" aria-hidden="true"><path d="M3 9h6l3-4h8l3 4h6v19H3Z"/><circle cx="16" cy="18" r="6"/></svg><strong>—/{p.required}</strong><span>{p.name}</span></button>)}</div>
            <small className="setup-unknown">Saved photo counts unavailable · storage not connected</small>
          </section>
          <section className="setup-panel setup-notes">
            <label className="setup-field"><span>Notes</span><textarea rows={2} value={draft.notes} onChange={e=>setField("notes",e.target.value)} placeholder="Add notes…" maxLength={2000}/></label></section>
        </div>
      </div>
    </div>
    {!editing&&<footer className="setup-footer"><button type="button" onClick={()=>setDialog("clear")}>Clear Fields</button>
      <span>{missing.critical.length} critical · {missing.noncritical.length} noncritical gaps</span><button type="button" className="setup-continue" onClick={()=>requestContinue("main")}>Confirm &amp; Continue</button></footer>}
    {menu&&<WorkingMenu current="setup" onDeveloper={()=>{setMenu(false);onDeveloper();}} onSettings={()=>{setMenu(false);onSettings();}} onArchive={()=>{setMenu(false);onArchive();}} onClose={()=>setMenu(false)} onMain={()=>requestContinue("main")} onSetup={()=>setMenu(false)} onLighting={()=>requestContinue("lighting")} onStatus={()=>{setMenu(false);onStatus("Overview");}} onStartup={onStartup} onLogout={onLogout}/>}
    {dialog&&<div className="overlay" onClick={close}><section className="dialog setup-dialog" role="dialog" aria-modal="true" onClick={e=>e.stopPropagation()}>
      {dialog==="clear"?<><h2>Clear fields?</h2><p>Clear only this local TEST draft. No records or photographs are deleted.</p><div className="actions"><button type="button" onClick={close}>Cancel</button><button type="button" onClick={()=>{onDraft(blankSetup());close();}}>Clear Fields</button></div></>:
      dialog==="change-object"?<><h2>Change blade?</h2><p>The entered serial belongs to the previous blade context. Clear it before selecting another blade.</p><div className="actions"><button type="button" onClick={close}>Cancel</button><button type="button" onClick={()=>{if(pendingBlade)onDraft(prev=>({...prev,...pendingBlade,serial:""}));close();}}>Change blade</button></div></>:
      <><h2>{dialog==="critical"?"Confirm critical omissions":"Incomplete inspection data"}</h2>
        <p>TEST preview only. No Mission or photos will be registered.</p>
        <div className="setup-omissions">{missing.critical.length>0&&<><strong>Critical</strong><ul>{missing.critical.map(x=><li key={x}>{x}</li>)}</ul></>}
        {dialog==="omissions"&&missing.noncritical.length>0&&<><strong>Noncritical</strong><ul>{missing.noncritical.map(x=><li key={x}>{x}</li>)}</ul></>}</div>
        <div className="actions"><button type="button" onClick={close}>Return to Setup</button><button type="button" className="setup-continue" onClick={()=>{if(dialog==="omissions"&&missing.critical.length)setDialog("critical");else{close();onContinue({...draft},destination);}}}>Continue</button></div>
      </>}
    </section></div>}
  </main>;
}
