import { createContext, useContext, useEffect, useMemo, useState, useSyncExternalStore, type ReactNode } from "react";
import { DataTransport, type TransportStatus } from "../services/dataTransport";
import { WssStateRuntime, type RuntimeStatus } from "../services/wssStateRuntime";
import { PreviewSession, type SessionSnapshot } from "../services/previewSession";
import type { LinkSnapshot } from "../services/stateConnection";
import { useWebStateStore } from "./WebStateProvider";
import type { DataRecord } from "./webStateStore";

type SyncFailure = Readonly<{stage:string;kind:string}>;
type Runtime = { transport: DataTransport | WssStateRuntime; status: TransportStatus; revision: number;
  demandAvailable: boolean; syncFailure: SyncFailure | null; session?: PreviewSession;
  sessionState?: SessionSnapshot; link?: LinkSnapshot };
export function presentationStatus(status: RuntimeStatus): TransportStatus {
  switch(status) {
    case "CONNECTING": return "SYNCING";
    case "RECOVERING": case "RETRY_REQUIRED": return "UNAVAILABLE";
    default: return status;
  }
}
const RuntimeContext = createContext<Runtime | null>(null);

// App's existing session checks alone invoke start/stop. No second auth loop.
export function DataRuntimeProvider({ children }: { children: ReactNode }) {
  const store = useWebStateStore();
  const [state, setState] = useState<{status:TransportStatus; revision:number}>({status:"STOPPED",revision:0});
  const [transport] = useState(() => new DataTransport(store, {
    maxConsumers: 16, // Bound for current preview widgets; not a qualified production limit.
    onStatus: status => setState(prev => ({status,revision:prev.revision+1}))
  }));
  useEffect(() => () => transport.stop(), [transport]);
  const value = useMemo(() => ({transport,...state,demandAvailable:state.status==="READY",
    syncFailure:transport.syncFailure}),[transport,state]);
  return <RuntimeContext.Provider value={value}>{children}</RuntimeContext.Provider>;
}
// Prepared only: App still mounts DataRuntimeProvider (REST) until the
// approved Retry UI and activation block. This provider never co-mounts REST.
export function WssDataRuntimeProvider({ children }: { children: ReactNode }) {
  const store = useWebStateStore();
  const [,refresh] = useState(0);
  const [owners] = useState(() => {
    let session: PreviewSession;
    const transport = new WssStateRuntime(store,{origin:window.location.origin,maxConsumers:16,
      onStatus:status=>session.onRuntimeStatus(status)});
    session = new PreviewSession(transport,{onState:()=>refresh(n=>n+1)});
    return {transport,session};
  });
  const {transport,session}=owners;
  useEffect(()=>{
    session.start();
    return ()=>session.stop();
  },[session]);
  const failure=transport.failure;
  const value:Runtime={transport,session,sessionState:session.snapshot,link:transport.link,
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
export function useLiveGroup(group: string, ids: readonly string[], interval: number, enabled=true): LiveGroupView {
  const store = useWebStateStore();
  const {transport,status,revision,demandAvailable,syncFailure} = useDataRuntime();
  useEffect(() => {
    if (!enabled || !demandAvailable ||
        (transport instanceof DataTransport ? transport.status!=="READY" : !transport.demandAvailable)) return;
    try {
      const handle = transport.acquire(group,"Screen",interval);
      return () => handle.release();
    } catch (error) {
      // A changed/missing group must not crash or invent data in the HUD.
      console.error("Preview data subscription unavailable",group,error);
    }
  },[enabled,demandAvailable,revision,transport,group,interval]);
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
  return {records,status,syncFailure,requestMs:enabled?transport.getGroupRequestMs(group):null};
}
