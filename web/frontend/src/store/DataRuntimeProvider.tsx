import { createContext, useContext, useEffect, useMemo, useState, useSyncExternalStore, type ReactNode } from "react";
import { DataTransport, type TransportStatus, type SyncFailure } from "../services/dataTransport";
import { useWebStateStore } from "./WebStateProvider";
import type { DataRecord } from "./webStateStore";

type Runtime = { transport: DataTransport; status: TransportStatus; revision: number };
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
  const value = useMemo(() => ({transport,...state}),[transport,state]);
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
  const {transport,status,revision} = useDataRuntime();
  useEffect(() => {
    if (!enabled || status !== "READY" || transport.status !== "READY") return;
    try {
      const handle = transport.acquire(group,"Screen",interval);
      return () => handle.release();
    } catch (error) {
      // A changed/missing group must not crash or invent data in the HUD.
      console.error("Preview data subscription unavailable",group,error);
    }
  },[enabled,status,revision,transport,group,interval]);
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
  return {records,status,syncFailure:transport.syncFailure,requestMs:enabled?transport.getGroupRequestMs(group):null};
}
