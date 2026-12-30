import { createContext, useContext, useEffect, useMemo, useState, useSyncExternalStore, type ReactNode } from "react";
import type { TransportStatus } from "../services/dataTransport";
import { WssStateRuntime, type RuntimeStatus } from "../services/wssStateRuntime";
import { PreviewSession, type SessionSnapshot } from "../services/previewSession";
import { ControlChannel, type ControlSnapshot, type CaptureCamera, type CapturePreset, type PowerAction } from "../services/controlChannel";
import type {MotionPad,MotionPhase} from "../services/manualMotion";
import type { LinkSnapshot } from "../services/stateConnection";
import { useWebStateStore } from "./WebStateProvider";
import type { DataRecord } from "./webStateStore";

type SyncFailure = Readonly<{stage:string;kind:string}>;
type Runtime = { transport: WssStateRuntime; status: TransportStatus; revision: number;
  demandAvailable: boolean; syncFailure: SyncFailure | null; session: PreviewSession;
  sessionState: SessionSnapshot; link: LinkSnapshot; control: ControlSnapshot; takeControl:()=>boolean; releaseControl:()=>boolean;capturePhoto:(camera:CaptureCamera,preset:CapturePreset)=>boolean;captureGroup:(cameras:readonly CaptureCamera[],preset:CapturePreset)=>boolean;selectCapturePreset:(preset:CapturePreset,expectedRevision:number)=>boolean;requestPower:(action:PowerAction)=>string|null;clearPower:()=>void;selectMotionSpeed:(percent:number,revision:number)=>boolean; resetMotionFault:()=>boolean; motionInput:(pad:MotionPad,phase:MotionPhase,x?:number,y?:number)=>void };
export function presentationStatus(status: RuntimeStatus): TransportStatus {
  switch(status) {
    case "CONNECTING": return "SYNCING";
    case "RECOVERING": case "RETRY_REQUIRED": return "UNAVAILABLE";
    default: return status;
  }
}
const RuntimeContext = createContext<Runtime | null>(null);

// One mounted WSS State runtime and existing Preview session owner.
export function WssDataRuntimeProvider({ children }: { children: ReactNode }) {
  const store = useWebStateStore();
  const [,refresh] = useState(0);
  const [owners] = useState(() => {
    let session: PreviewSession;
    const transport = new WssStateRuntime(store,{origin:window.location.origin,maxConsumers:16,
      onStatus:status=>session.onRuntimeStatus(status)});
    session = new PreviewSession(transport,{onState:()=>refresh(n=>n+1)});
    const control=new ControlChannel({origin:window.location.origin,onChange:()=>refresh(n=>n+1)});
    return {transport,session,control};
  });
  const {transport,session,control}=owners;
  useEffect(()=>{
    session.start();
    return ()=>session.stop();
  },[session]);
  const sessionState=session.snapshot, link=transport.link;
  const returning=sessionState.confirmedAccess&&sessionState.pending&&sessionState.state==="CHECKING"&&transport.status==="READY";
  const controlStream=(sessionState.workAllowed||returning)&&(sessionState.role==="INSPECTOR"||sessionState.role==="DEVELOPER")?link.streamId:null;
  useEffect(()=>{if(controlStream)control.start(controlStream);else control.stop();return ()=>control.stop();},[control,controlStream]);
  useEffect(()=>{
    if(!sessionState.confirmedAccess)control.clearCapture();
    return ()=>{control.clearCapture();};
  },[control,sessionState.role,sessionState.confirmedAccess]);
  const controlState=control.snapshot;
  const failure=transport.failure;
  const value:Runtime={transport,session,sessionState,link,control:controlStream&&controlState.stream===controlStream?controlState:{view:null,busy:false,connected:false,stream:null,action:null,lost:sessionState.confirmedAccess&&!sessionState.workAllowed,failure:null},
    takeControl:()=>sessionState.role==="DEVELOPER"&&!!controlStream&&control.snapshot.stream===controlStream&&control.take(),releaseControl:()=>sessionState.role==="DEVELOPER"&&!!controlStream&&control.snapshot.stream===controlStream&&control.release(),
    clearPower:()=>control.clearPower(),
    resetMotionFault:()=>sessionState.workAllowed&&!!controlStream&&control.snapshot.stream===controlStream&&control.resetMotionFault(),
    selectMotionSpeed:(percent,revision)=>sessionState.workAllowed&&!!controlStream&&control.snapshot.stream===controlStream&&control.selectMotionSpeed(percent,revision),
    motionInput:(pad,phase,x,y)=>{if(phase==="cancel"||phase==="up"||sessionState.workAllowed&&!!controlStream&&control.snapshot.stream===controlStream)control.motionInput(pad,phase,x,y);},
    requestPower:action=>sessionState.workAllowed&&!!controlStream&&control.snapshot.stream===controlStream?control.requestPower(action):null,
    selectCapturePreset:(preset,expectedRevision)=>sessionState.workAllowed&&!!controlStream&&control.snapshot.stream===controlStream&&control.selectPreset(preset,expectedRevision),
    capturePhoto:(camera,preset)=>sessionState.workAllowed&&!!controlStream&&control.snapshot.stream===controlStream&&control.capture(camera,preset),
    captureGroup:(cameras,preset)=>sessionState.workAllowed&&!!controlStream&&control.snapshot.stream===controlStream&&control.captureGroup(cameras,preset),
    status:presentationStatus(transport.status),revision:transport.revision,
    demandAvailable:transport.demandAvailable,
    syncFailure:failure===null?null:{stage:"WSS_SYNC",kind:failure}};
  return <RuntimeContext.Provider value={value}>{children}</RuntimeContext.Provider>;
}
export function useDataRuntime(): Runtime {
  const runtime = useContext(RuntimeContext);
  if (!runtime) throw new Error("Missing DataRuntimeProvider");
  return runtime;
}

export type LiveGroupView = {
  records: Readonly<Record<string,DataRecord|null>>;
  status: TransportStatus;
  syncFailure?: SyncFailure | null;
  requestMs: number | null;
};

const EMPTY: Readonly<Record<string,DataRecord|null>> = Object.freeze({});
// Only visible consumers subscribe. One store listener per selected ID; the
// immutable composite snapshot changes solely when a selected record changes.
export function useLiveGroup(ids: readonly string[], enabled=true): LiveGroupView {
  const store = useWebStateStore();
  const {transport,status,revision,demandAvailable,syncFailure} = useDataRuntime();
  useEffect(() => {
    if (!enabled || !demandAvailable || !transport.demandAvailable) return;
    try {
      const handles = transport.acquireIds(ids,"Screen");
      return () => handles.forEach(handle=>handle.release());
    } catch (error) {
      // A changed/missing group must not crash or invent data in the HUD.
      console.error("Preview data subscription unavailable",ids,error);
    }
  },[enabled,demandAvailable,revision,transport,ids]);
  const selected = useMemo(() => {
    let cached: Readonly<Record<string,DataRecord|null>> = EMPTY;
    return {
      subscribe(listener:()=>void) {
        if (!enabled) return () => {};
        const unsub = ids.map(id=>store.subscribe(id,listener));
        return () => unsub.forEach(fn=>fn());
      },
      getSnapshot() {
        if (!enabled) return EMPTY;
        const values=ids.map(id=>store.getData(id));
        if (Object.keys(cached).length!==ids.length || ids.some((id,i)=>cached[id]!==values[i]))
          cached=Object.freeze(Object.fromEntries(ids.map((id,i)=>[id,values[i]])));
        return cached;
      }
    };
  },[store,ids,enabled]);
  const records = useSyncExternalStore(selected.subscribe,selected.getSnapshot);
  return {records,status,syncFailure,requestMs:null};
}
