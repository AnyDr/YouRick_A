import { createContext, useCallback, useContext, useState, useSyncExternalStore, type ReactNode } from "react";
import { WebStateStore } from "./webStateStore";

const StoreContext = createContext<WebStateStore | null>(null);

// The store is created for this application instance without module-global state.
export function WebStateProvider({ children }: { children: ReactNode }) {
  const [store] = useState(() => new WebStateStore());
  return <StoreContext.Provider value={store}>{children}</StoreContext.Provider>;
}

// Integration services can use the instance; display widgets use the read hooks.
export function useWebStateStore(): WebStateStore {
  const store = useContext(StoreContext);
  if (!store) throw new Error("Missing WebStateProvider");
  return store;
}

export function useData(id: string) {
  const store = useWebStateStore();
  const subscribe = useCallback((listener: () => void) => store.subscribe(id, listener), [store, id]);
  const getSnapshot = useCallback(() => store.getData(id), [store, id]);
  return useSyncExternalStore(subscribe, getSnapshot);
}

export function useRegistry() {
  const store = useWebStateStore();
  const subscribe = useCallback((listener: () => void) => store.subscribeRegistry(listener), [store]);
  const getSnapshot = useCallback(() => store.getRegistry(), [store]);
  return useSyncExternalStore(subscribe, getSnapshot);
}
