import {useEffect,useRef,useState} from "react";
import {useDataRuntime,useLiveGroup} from "../../store/DataRuntimeProvider";
import {profileObservation} from "../system_status/livePresentation";

const PATH="/api/v1/development/network-management";
const PROFILE_IDS=["network.profile"] as const;
const PROFILES=["development","standalone","office"] as const;
type Profile=typeof PROFILES[number];
const LABEL:Record<Profile,string>={development:"Development",standalone:"Standalone",office:"Office"};
type Pending={id:string;target:Profile;phase:string;remaining_seconds:number};
type Status={state:"READY";status_revision:string;hardware_dispatch:false;command_enabled:boolean;profiles:Record<Profile,boolean>;origins:Partial<Record<Profile,string>>;
  current:Profile;confirmed:Profile|null;recovery:Profile|null;pending:Pending|null};
function profile(value:unknown):value is Profile{return typeof value==="string"&&PROFILES.some(p=>p===value);}
function origin(value:unknown):value is string{
  if(typeof value!=="string"||!/^https:\/\/\d{1,3}(\.\d{1,3}){3}:8000$/.test(value))return false;
  try{return new URL(value).origin===value;}catch{return false;}
}
function parseStatus(raw:unknown,revision:string,current:Profile,confirmed:Profile|null):Status{
  const v=raw as Status;
  if(!v||v.state!=="READY"||v.status_revision!==revision||v.hardware_dispatch!==false||
    typeof v.command_enabled!=="boolean"||v.current!==current||v.confirmed!==confirmed||!profile(v.current)||
    (v.confirmed!==null&&!profile(v.confirmed))||(v.recovery!==null&&!profile(v.recovery))||
    !v.profiles||!PROFILES.every(p=>typeof v.profiles[p]==="boolean")||
    !v.origins||!origin(v.origins[v.current])||
    !Object.values(v.origins).every(origin))throw Error("Invalid network status");
  const p=v.pending;
  if(p!==null&&(!p||!profile(p.target)||!/^([0-9a-f]{8}-([0-9a-f]{4}-){3}[0-9a-f]{12})$/.test(p.id)||
    !["switching","awaiting_confirmation","rollback_requested","rolling_back","rollback_failed"].includes(p.phase)||
    !Number.isInteger(p.remaining_seconds)||p.remaining_seconds<0||p.remaining_seconds>300))throw Error("Invalid transaction");
  return v;
}

export function NetworkProfilePanel(){
  const {sessionState,control}=useDataRuntime();
  const owns=!!control.connected&&!!control.view?.owned&&!control.view.link_warning&&!!control.view.lease_id;
  const authorized=sessionState.workAllowed&&sessionState.role==="DEVELOPER";
  const evidence=useLiveGroup(PROFILE_IDS,authorized);
  const observation=authorized&&evidence.status==="READY"?profileObservation(evidence.records["network.profile"]):null;
  // No protected origin can be verified while the active profile is unknown.
  const revision=observation?.active?observation.status_revision:null;
  const current=observation?.active??null;
  const confirmed=observation?.confirmed??null;
  const [details,setDetails]=useState<{status:Status;deadline:number|null}|null>(null);
  const [selected,setSelected]=useState<Profile|null>(null);
  const [loading,setLoading]=useState(false);
  const [statusIssue,setStatusIssue]=useState("");
  const [sending,setSending]=useState(false);
  const [waiting,setWaiting]=useState<{kind:"switch"|"confirm";target:Profile;until:number}|null>(null);
  const [message,setMessage]=useState("");
  const requestInFlight=useRef(false);
  // One bounded Developer-only details request per verified source revision,
  // or a new authorized evidence context. Heartbeats never re-fetch details.
  useEffect(()=>{
    setDetails(null);setStatusIssue("");setLoading(false);
    if(!revision||!current)return;
    const controller=new AbortController();
    let stopped=false;
    const started=performance.now();
    const timeout=setTimeout(()=>controller.abort(),4000);
    setLoading(true);
    async function readDetails(){
      try{
        const res=await fetch(PATH,{credentials:"same-origin",cache:"no-store",signal:controller.signal});
        if(!res.ok)throw Error(res.status===403?"Developer authorization required.":
          "Robot network transaction status unavailable (HTTP "+res.status+").");
        const next=parseStatus(await res.json(),revision!,current!,confirmed);
        // Full request duration is conservatively included in the local
        // countdown; this display is never rollback authority.
        if(!stopped&&!controller.signal.aborted)setDetails({status:next,
          deadline:next.pending?started+next.pending.remaining_seconds*1000:null});
      }catch(error){if(!stopped)setStatusIssue(error instanceof Error?error.message:"Could not verify network transaction status.");}
      finally{clearTimeout(timeout);if(!stopped)setLoading(false);}
    }
    void readDetails();
    return()=>{stopped=true;clearTimeout(timeout);controller.abort();};
  },[revision,current,confirmed]);
  const status=details&&details.status.status_revision===revision&&details.status.current===current&&
    details.status.confirmed===confirmed?details.status:null;
  const deadline=status?details?.deadline??null:null;
  const [now,setNow]=useState(()=>performance.now());
  useEffect(()=>{
    if(deadline===null)return;
    const initial=performance.now();
    setNow(initial);
    if(initial>=deadline)return;
    const timer=setInterval(()=>{const t=performance.now();setNow(t);if(t>=deadline)clearInterval(timer);},1000); // local rendering only; no I/O
    return()=>clearInterval(timer);
  },[deadline]);
  const pending=status?.pending??null;
  const target=pending?.target??selected??status?.current??null;
  const canApply=owns&&!!status?.command_enabled&&!!target&&status.profiles[target]&&!pending&&!sending&&!waiting&&
    (target!==status.current||status.recovery===target);
  const seconds=pending&&deadline!==null?Math.max(0,Math.ceil((deadline-now)/1000)):undefined;
  const canConfirm=owns&&!!status?.command_enabled&&!!pending&&pending.phase==="awaiting_confirmation"&&pending.target===status.current&&
    (seconds??0)>0&&!sending&&!waiting;
  const countdown=seconds===undefined?"--:--":
    String(Math.floor(seconds/60)).padStart(2,"0")+":"+String(seconds%60).padStart(2,"0");
  const phaseLabel=observation?.phase==="TRANSITION"?"Network transition · active unconfirmed":!status?(loading?"Checking network status…":"Network details unavailable"):
    !pending?(waiting?.kind==="switch"?"Waiting for target network…":"No pending switch"):
    pending.phase==="awaiting_confirmation"?(seconds===0?"Confirmation window expired":"Confirm "+LABEL[pending.target]):
    pending.phase==="rollback_failed"?"Recovery incomplete":
    pending.phase==="switching"?"Network change in progress":"Rolling back";
  async function send(kind:"switch"|"confirm"){
    if(requestInFlight.current||!status||(kind==="switch"?!canApply:!canConfirm))return;
    const destination=kind==="switch"?target!:pending!.target;
    const fallback=status.origins[destination];
    const address="https://yorik-a.local:8000"+(fallback?" (alternative: "+fallback+")":"");
    requestInFlight.current=true;setSending(true);
    setWaiting({kind,target:destination,until:Date.now()+(kind==="switch"?305000:35000)});
    setMessage(kind==="switch"?
      "Requesting switch. Join "+LABEL[destination]+" Wi-Fi, then open "+(address??"the configured HUD address")+". Log in as Developer, open Configuration and select Confirm Network Profile within 5 minutes.":
      "Confirmation requested. Waiting for verified status.");
    const controller=new AbortController();const timeout=setTimeout(()=>controller.abort(),7000);
    try{
      const res=await fetch(PATH+"/"+kind,{method:"POST",credentials:"same-origin",cache:"no-store",signal:controller.signal,
        headers:{"Content-Type":"application/json"},body:JSON.stringify({...(kind==="switch"?{profile:destination}:{id:pending!.id}),status_revision:status.status_revision,generation:control.view!.generation,lease_id:control.view!.lease_id})});
      const result=await res.json() as {state:string;hardware_dispatch?:boolean};
      if(res.status===202&&result.state==="NETWORK_ACCEPTED"&&result.hardware_dispatch===false){
        if(kind==="switch")setMessage("Request accepted. Join "+LABEL[destination]+" Wi-Fi and open "+(address??"the configured HUD address")+". Log in as Developer, open Configuration and select Confirm Network Profile within 5 minutes.");
        return;
      }
      if([400,401,403,409].includes(res.status)){
        setWaiting(null);setMessage("Request rejected: "+String(result.state??"NETWORK_UNAVAILABLE")+". Check current status before trying again.");
      }else setMessage("Request outcome unconfirmed. "+(kind==="switch"?"Check the target network or wait for rollback.":"Check the current profile status.")+" Do not repeat automatically.");
    }catch{setMessage(kind==="switch"?"Connection interrupted. Join "+LABEL[destination]+" Wi-Fi and open "+(address??"the configured HUD address")+". Log in as Developer to confirm.":"Confirmation outcome unconfirmed. Check the current profile status.");}
    finally{clearTimeout(timeout);requestInFlight.current=false;setSending(false);}
  }
  useEffect(()=>{
    if(!waiting)return;
    const timeout=setTimeout(()=>{
      setWaiting(null);
      setMessage("Check the active and confirmed profile before retrying.");
    },Math.max(0,waiting.until-Date.now()));
    return()=>clearTimeout(timeout);
  },[waiting]);
  useEffect(()=>{
    if(!status||!waiting)return;
    if(waiting.kind==="confirm"&&!status.pending){
      setMessage(status.current===waiting.target&&status.confirmed===waiting.target?
        "Confirmed: "+LABEL[waiting.target]+".":"Confirmation not completed; current profile: "+LABEL[status.current]+".");
      setSelected(null);setWaiting(null);
    }else if(waiting.kind==="switch"&&status.pending){
      setWaiting(null);setMessage("");
    }else if(Date.now()>=waiting.until){
      setWaiting(null);setMessage("Check the active and confirmed profile before retrying.");
    }
  },[status,waiting]);
  return <section className="system-card settings-panel network-profile-panel">
    <h2>Network Profile</h2>
    <div className="network-profile-status">
      <div><small>Active profile</small><strong>{current?LABEL[current]:observation?.phase==="TRANSITION"?"Unconfirmed":loading?"Checking…":"Unavailable"}</strong></div>
      <div><small>Confirmed</small><strong>{confirmed?LABEL[confirmed]:"—"}</strong></div>
    </div>
    {status?.command_enabled&&status?.recovery&&<p className="settings-note">Temporary recovery connection. Select and confirm a profile to retain it.</p>}
    <div className="network-profile-options" role="radiogroup" aria-label="Network profile">
      {PROFILES.map(p=><label key={p} className={"network-profile-option"+(target===p?" selected":"")}>
        <input type="radio" name="yorik-network-profile" checked={target===p} disabled={!owns||!status?.command_enabled||!status.profiles[p]||!!pending||sending||!!waiting}
          onChange={()=>{setSelected(p);setMessage("");}}/>
        <span><strong>{LABEL[p]}</strong><small>{p==="development"?"Existing development Wi-Fi":p==="standalone"?"YORIK-A · Direct terminal connection":status?.profiles.office?"Configured office Wi-Fi":"Not configured"}</small></span>
      </label>)}
    </div>
    <div className={"network-profile-pending"+(canConfirm?" network-confirm-required":"")}>
      <div className="network-profile-confirmation">
        <div className="network-profile-confirm-copy">
          <small>{pending?"Pending transaction":"Network confirmation"}</small>
          <strong role="status">{phaseLabel}</strong>
        </div>
        <div className="network-profile-clock">
          <small>Rollback in</small>
          <strong aria-label={seconds===undefined?"Countdown unavailable":countdown}>{countdown}</strong>
        </div>
      </div>
      {status?.command_enabled&&pending&&pending.phase==="awaiting_confirmation"&&<p className="network-profile-confirm-hint">{!owns&&<>Take Control in the Developer Control tab, then return here to confirm. </>}Confirm to keep {LABEL[pending.target]}. Otherwise the previous network will be restored.</p>}
      <div className="network-profile-actions">
        <button type="button" disabled={!canApply} onClick={()=>void send("switch")}>Apply Network Profile</button>
        <button type="button" className="network-profile-confirm" disabled={!canConfirm} onClick={()=>void send("confirm")}>Confirm Network Profile</button>
      </div>
    </div>
    {status&&!status.command_enabled&&<p className="settings-note">Network changes unavailable until SCH maintenance admission is implemented.</p>}
    {status?.command_enabled&&!owns&&pending?.phase!=="awaiting_confirmation"&&<p className="settings-note">Take Control in the Developer Control tab to apply or confirm.</p>}
    {status?.command_enabled&&!pending&&<p className="settings-note">Join the target Wi-Fi, reopen https://yorik-a.local:8000 and log in as Developer. Take Control, then return here to confirm within 5 minutes.</p>}
    {status&&<p className="network-profile-address">https://yorik-a.local:8000{target&&status.origins[target]?" · IP: "+status.origins[target]:""}</p>}
    {message&&<p className="settings-note" role="status">{message}</p>}
    {!status&&!loading&&<p className="settings-note" role="status">{statusIssue || "Network status unavailable."} Confirmation disabled.</p>}
  </section>;
}
