// Aggregates transport demand, not transport acknowledgements or local Store listeners.
export type SubscriptionClass = "Core" | "Operational" | "Screen" | "Extended";
const CLASSES = new Set<SubscriptionClass>(["Core", "Operational", "Screen", "Extended"]);
export const RELEASE_GRACE_MS = 3000;

export interface GroupDefinition {
  readonly id: string;
  /** Fastest permitted interval, supplied by the confirmed source/group contract. */
  readonly minIntervalMs: number | null;
  /** Bound configured by the owning application; no implicit unlimited subscriptions. */
  readonly maxConsumers: number;
}
export type SubscriptionChange =
  | { readonly type: "subscribe" | "update"; readonly group: string; readonly intervalMs: number | null }
  | { readonly type: "unsubscribe"; readonly group: string };
export interface SubscriptionHandle {
  update(requestedIntervalMs: number | null): void;
  release(): void;
}
type Timer = ReturnType<typeof setTimeout>;
export interface TimerDriver {
  schedule(callback: () => void, delayMs: number): Timer;
  cancel(timer: Timer): void;
}
const defaultTimers: TimerDriver = {
  schedule: (callback, delayMs) => setTimeout(callback, delayMs),
  cancel: timer => clearTimeout(timer),
};
interface Consumer {
  readonly category: SubscriptionClass;
  requestedIntervalMs: number | null;
}
interface GroupState {
  readonly definition: GroupDefinition;
  readonly consumers: Map<symbol, Consumer>;
  activeIntervalMs: number | null | undefined;
  timer: Timer | null;
  releaseToken: symbol | null;
}

function positiveInteger(value: number): boolean {
  return Number.isSafeInteger(value) && value > 0;
}

/** One manager per confirmed access context. No direct requests, polling or device I/O. */
export class SubscriptionManager {
  #groups = new Map<string, GroupState>();
  readonly #onChange: (change: SubscriptionChange) => void;
  readonly #timers: TimerDriver;

  constructor(
    groups: readonly GroupDefinition[],
    onChange: (change: SubscriptionChange) => void,
    timers: TimerDriver = defaultTimers,
  ) {
    this.#onChange = onChange;
    this.#timers = timers;
    for (const definition of groups) {
      if (typeof definition.id !== "string" || !definition.id.trim() ||
          definition.id !== definition.id.trim() || this.#groups.has(definition.id) ||
          (definition.minIntervalMs !== null && !positiveInteger(definition.minIntervalMs)) || !positiveInteger(definition.maxConsumers))
        throw new Error("Invalid or duplicate subscription group");
      this.#groups.set(definition.id, {
        definition: Object.freeze({ ...definition }), consumers: new Map(),
        activeIntervalMs: undefined, timer: null, releaseToken: null
      });
    }
  }

  #emit(change: SubscriptionChange): void {
    // This callback reports demand only. Do not equate dispatch with acceptance.
    // The transport can reconcile getPlan() if delivery/acknowledgement fails.
    try { this.#onChange(Object.freeze(change)); }
    catch (error) { console.error("Subscription demand listener failed", error); }
  }

  #cancelRelease(group: GroupState): void {
    group.releaseToken = null;
    const timer = group.timer;
    group.timer = null;
    if (timer !== null) this.#timers.cancel(timer);
  }

  #reconcile(group: GroupState): void {
    if (!group.consumers.size) return;
    let fastest = Infinity;
    for (const consumer of group.consumers.values())
      if (consumer.requestedIntervalMs !== null) fastest = Math.min(fastest, consumer.requestedIntervalMs);
    const intervalMs = group.definition.minIntervalMs === null ? null : Math.max(fastest, group.definition.minIntervalMs);
    const previous = group.activeIntervalMs;
    if (previous === intervalMs) return;
    group.activeIntervalMs = intervalMs;
    this.#emit({ type: previous === undefined ? "subscribe" : "update", group: group.definition.id, intervalMs });
  }

  #deactivate(group: GroupState): void {
    this.#cancelRelease(group);
    if (group.activeIntervalMs === undefined) return;
    group.activeIntervalMs = undefined;
    this.#emit({ type: "unsubscribe", group: group.definition.id });
  }

  #scheduleRelease(group: GroupState): void {
    if (group.releaseToken !== null || group.activeIntervalMs === undefined) return;
    const token = Symbol("release");
    group.releaseToken = token;
    try {
      // Token guards against a canceled callback already queued by the scheduler.
      group.timer = this.#timers.schedule(() => {
        if (group.releaseToken !== token || group.consumers.size ||
            this.#groups.get(group.definition.id) !== group) return;
        group.releaseToken = null;
        group.timer = null;
        this.#deactivate(group);
      }, RELEASE_GRACE_MS);
    } catch (error) {
      // Do not leak a subscription if a timer cannot be scheduled.
      this.#deactivate(group);
      console.error("Subscription release scheduling failed", error);
    }
  }

  acquire(groupId: string, category: SubscriptionClass, requestedIntervalMs: number | null): SubscriptionHandle {
    const group = this.#groups.get(groupId);
    if (!group || !CLASSES.has(category) || (group.definition.minIntervalMs === null ? requestedIntervalMs !== null : requestedIntervalMs === null || !positiveInteger(requestedIntervalMs)))
      throw new Error("Unknown group or invalid subscription request");
    if (group.consumers.size >= group.definition.maxConsumers)
      throw new Error("Subscription consumer limit reached: " + groupId);
    this.#cancelRelease(group);
    const token = Symbol("consumer");
    const consumer: Consumer = { category, requestedIntervalMs };
    group.consumers.set(token, consumer);
    this.#reconcile(group);
    return Object.freeze({
      update: (intervalMs: number | null) => {
        if (this.#groups.get(groupId) !== group || !group.consumers.has(token))
          throw new Error("Inactive subscription handle");
        if (group.definition.minIntervalMs === null ? intervalMs !== null : intervalMs === null || !positiveInteger(intervalMs)) throw new Error("Invalid requested interval");
        consumer.requestedIntervalMs = intervalMs;
        this.#reconcile(group);
      },
      release: () => {
        if (this.#groups.get(groupId) !== group || !group.consumers.delete(token)) return;
        if (group.consumers.size) this.#reconcile(group);
        else this.#scheduleRelease(group);
      }
    });
  }

  /** Revoke a group immediately; restoring access requires a new confirmed context. */
  revoke(groupId: string): void {
    const group = this.#groups.get(groupId);
    if (!group) return;
    this.#groups.delete(groupId);
    group.consumers.clear();
    this.#deactivate(group);
  }

  /** Ends this access context. A fresh manager must be explicitly constructed. */
  reset(): void {
    const groups = [...this.#groups.values()];
    this.#groups.clear();
    for (const group of groups) {
      group.consumers.clear();
      this.#deactivate(group);
    }
  }

  /** Desired active plan, including grace-period subscriptions. Not server ACKs. */
  getPlan(): readonly Readonly<{ group: string; intervalMs: number | null }>[] {
    const plan = [];
    for (const group of this.#groups.values()) {
      if (group.activeIntervalMs !== undefined)
        plan.push(Object.freeze({ group: group.definition.id, intervalMs: group.activeIntervalMs }));
    }
    return Object.freeze(plan);
  }

  getStats() {
    let activeGroups = 0, consumers = 0, releaseTimers = 0;
    const byClass: Record<SubscriptionClass, number> = { Core: 0, Operational: 0, Screen: 0, Extended: 0 };
    for (const group of this.#groups.values()) {
      if (group.activeIntervalMs !== undefined) activeGroups++;
      if (group.releaseToken !== null) releaseTimers++;
      consumers += group.consumers.size;
      for (const consumer of group.consumers.values()) byClass[consumer.category]++;
    }
    return { configuredGroups: this.#groups.size, activeGroups, consumers, releaseTimers, byClass };
  }
}
