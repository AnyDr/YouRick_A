// Fixed isolated Preview power API; no general robot command path.
import {useEffect,useRef,useState} from "react";
const PATH="/api/v1/development/maintenance";
export type PowerAction="reboot"|"shutdown";
type Result={state:string;hardware_dispatch?:boolean};
const states=new Set(["DISABLED","AUTH_REQUIRED","LEASE_REQUIRED","READY","FORBIDDEN","INVALID_REQUEST","POWER_PENDING","POWER_ACCEPTED","POWER_UNCONFIRMED"]);
export function useDeveloperMaintenance(key:string|null){
  const [state,setState]=useState("CHECKING"),[pending,setPending]=useState(false),[message,setMessage]=useState("");
  const active=useRef<AbortController|null>(null);
  const [checkedKey,setCheckedKey]=useState<string|null>(null);
  function check(){
    if(active.current||key===null)return;
    const controller=new AbortController();active.current=controller;setCheckedKey(key);setState("CHECKING");setPending(true);setMessage("");
    const timeout=setTimeout(()=>controller.abort(),5000);
    void (async()=>{
      try{
        const res=await fetch(PATH,{credentials:"same-origin",cache:"no-store",signal:controller.signal});
        const data=await res.json() as Result;if(active.current!==controller)return;
        if(data.hardware_dispatch!==false||!states.has(data.state)||(data.state==="READY"&&!res.ok))throw Error("Invalid response");
        setState(data.state);
      }catch{if(active.current===controller){setState("UNAVAILABLE");setMessage("Maintenance service unavailable.");}}
      finally{clearTimeout(timeout);if(active.current===controller){active.current=null;setPending(false);}}
    })();
  }
  useEffect(()=>{if(key===null){setCheckedKey(null);setPending(false);}else check();return ()=>{const c=active.current;active.current=null;c?.abort();};},[key]);
  const current=key!==null&&checkedKey===key;
  return {state:key===null?"LEASE_REQUIRED":current?state:"CHECKING",pending:key!==null&&(!current||pending),message:current?message:"",check};
}
export type PowerReceipt="ACCEPTED"|"UNCONFIRMED"|"REJECTED";
export async function sendMaintenancePower(action:PowerAction,generation:string,lease_id:string):Promise<PowerReceipt>{
  const controller=new AbortController();const timeout=setTimeout(()=>controller.abort(),8000);
  try{
    const res=await fetch(PATH+"/power",{method:"POST",credentials:"same-origin",cache:"no-store",signal:controller.signal,
      headers:{"Content-Type":"application/json"},body:JSON.stringify({action,generation,lease_id})});
    const data=await res.json() as Result;
    if(data.hardware_dispatch!==false||!states.has(data.state))return "UNCONFIRMED";
    if(res.status===202&&data.state==="POWER_ACCEPTED")return "ACCEPTED";
    if([400,401,403].includes(res.status))return "REJECTED";
    return "UNCONFIRMED";
  }catch{return "UNCONFIRMED";}finally{clearTimeout(timeout);}
}
