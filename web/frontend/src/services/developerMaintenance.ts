// Separate, scoped Preview maintenance API; no general robot command path.
import {useEffect,useRef,useState} from "react";

const PATH="/api/v1/development/maintenance";
export type PowerAction="reboot"|"shutdown";
type Endpoint=""|"/authorize";
type Result={state:string;retry_after?:number;hardware_dispatch?:boolean};
const states=new Set(["DISABLED","AUTH_REQUIRED","DEVELOPER_REQUIRED","READY","PIN_LOCKED","RETRY_LATER","DEVELOPER_OCCUPIED","FORBIDDEN","INVALID_REQUEST","POWER_PENDING","POWER_ACCEPTED","POWER_UNCONFIRMED"]);

export function useDeveloperMaintenance(){
  const [state,setState]=useState("CHECKING");
  const [pending,setPending]=useState(false);
  const [message,setMessage]=useState("");
  const active=useRef<AbortController|null>(null);
  function request(endpoint:Endpoint,body?:{pin:string}){
    if(active.current)return;
    const controller=new AbortController();
    active.current=controller;setPending(true);setMessage("");
    const timeout=setTimeout(()=>controller.abort(),5000);
    void (async()=>{
      try{
        const res=await fetch(PATH+endpoint,{method:body?"POST":"GET",credentials:"same-origin",cache:"no-store",
          signal:controller.signal,...(body?{headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{})});
        const data=await res.json() as Result;
        if(active.current!==controller)return;
        if(data.hardware_dispatch!==false||!states.has(data.state))throw Error("Invalid maintenance response");
        if(data.state==="READY"&&!res.ok)throw Error("Invalid authorization");
        setState(data.state);
        if(data.state==="DEVELOPER_REQUIRED"&&endpoint==="/authorize")setMessage("Incorrect Developer PIN.");
        if(data.state==="PIN_LOCKED")setMessage("PIN locked. Retry after "+Math.ceil((data.retry_after??900)/60)+" min.");
        if(data.state==="RETRY_LATER")setMessage("Wait a moment and retry.");
        if(data.state==="DEVELOPER_OCCUPIED")setMessage("Another Developer session is active.");
      }catch{
        if(active.current!==controller)return;
        setState("UNAVAILABLE");
        setMessage("Maintenance service unavailable.");
      }finally{
        clearTimeout(timeout);
        if(active.current===controller){active.current=null;setPending(false);}
      }
    })();
  }
  useEffect(()=>{
    request("");
    return ()=>{const controller=active.current;active.current=null;controller?.abort();};
  },[]);
  return {state,pending,message,check:()=>request(""),authorize:(pin:string)=>request("/authorize",{pin})};
}

export const requiresDeveloperPin=(state:string)=>["DEVELOPER_REQUIRED","PIN_LOCKED","RETRY_LATER","DEVELOPER_OCCUPIED"].includes(state);


// Called once by the application-level progress owner, never by a retry timer.
export type PowerReceipt="ACCEPTED"|"UNCONFIRMED"|"REJECTED";
export async function sendMaintenancePower(action:PowerAction):Promise<PowerReceipt>{
  const controller=new AbortController();
  const timeout=setTimeout(()=>controller.abort(),8000);
  try{
    const res=await fetch(PATH+"/power",{method:"POST",credentials:"same-origin",cache:"no-store",
      signal:controller.signal,headers:{"Content-Type":"application/json"},body:JSON.stringify({action})});
    const data=await res.json() as Result;
    if(data.hardware_dispatch!==false||!states.has(data.state))return "UNCONFIRMED";
    if(res.status===202&&data.state==="POWER_ACCEPTED")return "ACCEPTED";
    if([400,401,403].includes(res.status))return "REJECTED";
    // 409 can mean an earlier command is latched; do not imply execution was denied.
    return "UNCONFIRMED";
  }catch{return "UNCONFIRMED";}
  finally{clearTimeout(timeout);}
}
