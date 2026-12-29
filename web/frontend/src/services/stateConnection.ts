// One read-only State link. The owning Runtime confirms session access and
// later marks synchronization complete; this module never logs in or out.
import { advanceStateSequence, decodeStateMessage, encodeStateRequest, ProtocolError,
  type StateEnvelope, type StateRequest, type StreamCursor, type ProtocolErrorCode } from "./stateProtocol";
import type { TimerDriver } from "./subscriptionManager";

export const STATE_TIMEOUT_MS = 3000;
export const INITIAL_WINDOW_MS = 60000;
type Timer = ReturnType<typeof setTimeout>;
const defaultTimers: TimerDriver = {schedule: (cb, ms) => setTimeout(cb, ms), cancel: t => clearTimeout(t)};
type Socket = Pick<WebSocket, "readyState" | "onopen" | "onmessage" | "onerror" | "onclose" | "close" | "send">;
type SocketFactory = (url: string) => Socket;
const OPEN = 1, CLOSING = 2, CLOSED = 3;

export type LinkStatus = "STOPPED" | "CONNECTING" | "CONNECTED" | "RECONNECTING" | "RETRY_REQUIRED";
export type LinkMode = "INITIAL" | "OPERATIONAL";
export type LinkFailure = ProtocolErrorCode | "CONNECT_FAILED" | "TIMEOUT" | "SOCKET_ERROR" |
  "CLOSED" | "INVALID_HELLO" | "INVALID_HEARTBEAT" | "CONSUMER_ERROR";
export type PreviewHello = Readonly<{
  robot_id: null; boot_id: string | null; preview_generation: string;
  registry_revision: number; mode: "DEVELOPMENT"; hardware_dispatch: false;
}>;
export type LinkSnapshot = Readonly<{
  status: LinkStatus; mode: LinkMode; retryAvailable: boolean;
  attempts: number; outageMs: number; failure: LinkFailure | null; closeCode: number | null;
  hello: PreviewHello | null; streamId: string | null;
}>;
type Options = {
  origin: string; createSocket?: SocketFactory; now?: () => number; timers?: TimerDriver;
  onState?: (state: LinkSnapshot) => void; onMessage?: (message: StateEnvelope) => void;
};

// Caller supplies location.origin (tests inject it). No credentials, query,
// arbitrary path or fallback to insecure LAN WebSocket.
export function stateSocketUrl(origin: string): string {
  const url = new URL(origin);
  if (url.origin !== origin || (url.protocol !== "https:" &&
      !(url.protocol === "http:" && ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname))))
    throw new Error("Invalid State origin");
  return (url.protocol === "https:" ? "wss://" : "ws://") + url.host + "/ws/v1/state";
}
function helloFrom(message: StateEnvelope): PreviewHello | null {
  const p = message.payload, boot = p.boot_id, generation = p.preview_generation, revision = p.registry_revision;
  if (p.robot_id !== null || (boot !== null && (typeof boot !== "string" ||
      !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(boot) || boot.length !== 36)) ||
      typeof generation !== "string" || !generation.length || generation.length > 128 ||
      /[^\x21-\x7e]/.test(generation) || typeof revision !== "number" ||
      !Number.isSafeInteger(revision) || revision <= 0 ||
      p.mode !== "DEVELOPMENT" || p.hardware_dispatch !== false) return null;
  return Object.freeze({robot_id:null, boot_id:boot, preview_generation:generation,
    registry_revision:revision, mode:"DEVELOPMENT", hardware_dispatch:false});
}

export class StateConnection {
  readonly #options: Options;
  readonly #url: string;
  readonly #createSocket: SocketFactory;
  readonly #now: () => number;
  readonly #timers: TimerDriver;
  #socket: Socket | null = null;
  #closing = false;
  #running = false;
  #epoch = 0;
  #timer: Timer | null = null;
  #timerToken: symbol | null = null;
  #deadline: number | null = null;
  #outageSince: number | null = null;
  #status: LinkStatus = "STOPPED";
  #mode: LinkMode = "INITIAL";
  #cursor: StreamCursor | null = null;
  #hello: PreviewHello | null = null;
  #attempts = 0;
  #failure: LinkFailure | null = null;
  #closeCode: number | null = null;

  constructor(options: Options) {
    this.#options = options;
    this.#url = stateSocketUrl(options.origin);
    this.#createSocket = options.createSocket ?? (url => new WebSocket(url));
    this.#now = options.now ?? (() => performance.now());
    this.#timers = options.timers ?? defaultTimers;
  }
  get snapshot(): LinkSnapshot {
    const outageMs = this.#outageSince === null ? 0 : Math.max(0, this.#now() - this.#outageSince);
    return Object.freeze({status:this.#status, mode:this.#mode, attempts:this.#attempts, outageMs,
      retryAvailable:this.#running && this.#socket === null && (this.#status === "RETRY_REQUIRED" ||
        (this.#mode === "OPERATIONAL" && this.#status === "RECONNECTING" && outageMs >= INITIAL_WINDOW_MS)),
      failure:this.#failure, closeCode:this.#closeCode, hello:this.#hello,
      streamId:this.#cursor?.streamId ?? null});
  }
  #emit(): void {
    try { this.#options.onState?.(this.snapshot); }
    catch { console.error("State connection status listener failed"); }
  }
  #cancelTimer(): void {
    this.#timerToken = null;
    if (this.#timer !== null) this.#timers.cancel(this.#timer);
    this.#timer = null;
    this.#deadline = null;
  }
  #arm(delay: number, callback: () => void): void {
    this.#cancelTimer();
    const token = Symbol(), epoch = this.#epoch;
    this.#timerToken = token;
    this.#timer = this.#timers.schedule(() => {
      if (!this.#running || epoch !== this.#epoch || this.#timerToken !== token) return;
      this.#timer = null; this.#timerToken = null;
      callback();
    }, Math.max(0, Math.ceil(delay)));
  }
  #remaining(): number {
    return this.#mode === "INITIAL" && this.#outageSince !== null
      ? INITIAL_WINDOW_MS - (this.#now() - this.#outageSince) : Infinity;
  }

  start(mode: LinkMode = "INITIAL"): void {
    if (this.#running) return; // An exhausted cycle requires explicit retry, not start spam.
    this.#running = true; this.#epoch++;
    this.#mode = mode; this.#outageSince = this.#now();
    this.#attempts = 0; this.#failure = null; this.#closeCode = null;
    if (this.#socket === null) this.#connect();
    else this.#waitForClose(); // Native close can still be in progress after stop().
  }
  // An accepted Hello only confirms the State link. Runtime calls this after
  // its first successful synchronization, not merely after socket open/Hello.
  markOperational(): boolean {
    if (!this.#running || this.#status !== "CONNECTED" || !this.#hello) return false;
    if (this.#mode !== "OPERATIONAL") { this.#mode = "OPERATIONAL"; this.#emit(); }
    return true;
  }
  // The consumer must name the current stream. Never send on a replacement
  // socket or bypass the read-only request encoder.
  send(streamId: string, request: StateRequest): boolean {
    const socket = this.#socket;
    if (!socket || !this.#current(socket) || this.#status !== "CONNECTED" ||
        this.#cursor?.streamId !== streamId || socket.readyState !== OPEN) return false;
    const text = encodeStateRequest(streamId, request);
    try { socket.send(text); return true; }
    catch { if (this.#current(socket)) this.#failed("SOCKET_ERROR"); return false; }
  }
  // An uncertain subscription plan needs a fresh stream, not a session logout.
  reconnect(streamId: string): boolean {
    if (this.#status !== "CONNECTED" || this.#cursor?.streamId !== streamId) return false;
    this.#failed("CONSUMER_ERROR");
    return true;
  }
  retry(): boolean {
    if (!this.snapshot.retryAvailable) return false;
    this.#cancelTimer();
    if (this.#mode === "INITIAL") {
      this.#outageSince = this.#now(); this.#attempts = 0; this.#failure = null; this.#closeCode = null;
    }
    this.#connect();
    return true;
  }
  stop(): void {
    this.#running = false; this.#epoch++;
    this.#cancelTimer();
    this.#cursor = this.#hello = null; this.#outageSince = null;
    this.#attempts = 0; this.#failure = null; this.#closeCode = null;
    this.#mode = "INITIAL"; this.#status = "STOPPED";
    this.#closeSocket();
    this.#emit();
  }

  #exhausted(): void {
    this.#cancelTimer();
    this.#status = "RETRY_REQUIRED";
    this.#emit();
  }
  #connect(): void {
    if (!this.#running || this.#socket !== null) return;
    if (this.#remaining() <= 0) { this.#exhausted(); return; }
    this.#cancelTimer();
    this.#cursor = this.#hello = null; this.#attempts++;
    this.#status = "CONNECTING";
    const epoch = this.#epoch;
    this.#emit();
    if (!this.#running || epoch !== this.#epoch || this.#socket !== null) return;
    let socket: Socket;
    try { socket = this.#createSocket(this.#url); }
    catch { this.#failure = "CONNECT_FAILED"; this.#scheduleRetry(); return; }
    this.#socket = socket;
    this.#closing = false;
    // Open is deliberately not READY. Await the first validated Hello.
    socket.onopen = () => {};
    socket.onmessage = event => this.#receive(socket, event.data);
    socket.onerror = () => { if (this.#current(socket)) this.#failed("SOCKET_ERROR"); };
    socket.onclose = event => this.#closed(socket, event.code);
    this.#watch(Math.min(STATE_TIMEOUT_MS, this.#remaining()));
  }
  #watch(delay: number): void {
    const deadline = this.#now() + Math.max(0, delay);
    this.#arm(delay, () => {
      if (this.#deadline !== deadline) return;
      if (this.#now() < deadline) { this.#watch(deadline - this.#now()); return; }
      this.#failed("TIMEOUT");
    });
    this.#deadline = deadline;
  }
  #current(socket: Socket): boolean {
    return this.#running && this.#socket === socket && !this.#closing;
  }
  #receive(socket: Socket, text: unknown): void {
    if (!this.#current(socket) || socket.readyState !== OPEN) return;
    if (this.#deadline !== null && this.#now() >= this.#deadline) { this.#failed("TIMEOUT"); return; }
    let message: StateEnvelope, cursor: StreamCursor;
    try {
      message = decodeStateMessage(text);
      cursor = advanceStateSequence(this.#cursor, message);
    } catch (error) {
      this.#failed(error instanceof ProtocolError ? error.code : "INVALID_MESSAGE");
      return;
    }
    if (message.type === "state.heartbeat" && Object.keys(message.payload).length) {
      this.#failed("INVALID_HEARTBEAT"); return;
    }
    const first = this.#cursor === null;
    if (first) {
      const hello = helloFrom(message);
      if (!hello) { this.#failed("INVALID_HELLO"); return; }
      this.#hello = hello; this.#outageSince = null;
      this.#failure = null; this.#closeCode = null;
      this.#status = "CONNECTED";
    }
    this.#cursor = cursor;
    this.#watch(STATE_TIMEOUT_MS);
    if (first) this.#emit();
    if (!this.#current(socket)) return;
    try { this.#options.onMessage?.(message); }
    catch { if (this.#current(socket)) this.#failed("CONSUMER_ERROR"); }
  }
  #failed(failure: LinkFailure): void {
    if (!this.#running || this.#closing) return;
    const socket = this.#socket;
    this.#failure = failure;
    if (this.#outageSince === null) { this.#outageSince = this.#now(); this.#attempts = 0; }
    this.#cursor = this.#hello = null;
    this.#cancelTimer();
    this.#waitForClose();
    if (this.#socket === socket) this.#closeSocket(failure === "TIMEOUT" ? 4101 : failure === "SOCKET_ERROR" ? 4103 : 4102);
  }
  #waitForClose(): void {
    this.#status = "RECONNECTING";
    if (this.#remaining() <= 0) this.#exhausted();
    else {
      const left = this.#remaining();
      if (Number.isFinite(left)) this.#arm(left, () => this.#exhausted());
      this.#emit();
    }
  }
  #closeSocket(code?: number): void {
    const socket = this.#socket;
    if (!socket || this.#closing) return;
    this.#closing = true;
    if (socket.readyState === CLOSED) { this.#closed(socket, null); return; }
    if (socket.readyState !== CLOSING) {
      // Browser has no force-abort API. Do not start a second socket while the
      // previous one is closing, even if a close event is delayed.
      try { socket.close(code); } catch { /* Wait for native close; never bypass the fence. */ }
    }
  }
  #closed(socket: Socket, code: number | null): void {
    if (this.#socket !== socket) return;
    const wasClosing = this.#closing;
    socket.onopen = socket.onmessage = socket.onerror = socket.onclose = null;
    this.#socket = null; this.#closing = false;
    if (!this.#running) return;
    this.#cancelTimer();
    this.#closeCode = code;
    if (!wasClosing) {
      this.#failure = "CLOSED"; // 1008/1006/handshake failure are not proof of auth revocation.
      if (this.#outageSince === null) { this.#outageSince = this.#now(); this.#attempts = 0; }
      this.#hello = this.#cursor = null;
    }
    this.#scheduleRetry();
  }
  #scheduleRetry(): void {
    if (!this.#running || this.#socket !== null) return;
    this.#cancelTimer();
    if (this.#remaining() <= 0 || this.#status === "RETRY_REQUIRED") { this.#exhausted(); return; }
    const elapsed = this.#outageSince === null ? 0 : this.#now() - this.#outageSince;
    const delay = elapsed < 10000 ? 1000 : elapsed < 60000 ? 3000 : 5000;
    this.#status = "RECONNECTING";
    // If an operational idle retry would cross 60 s, expose manual Retry
    // at that boundary, then begin the 5 s cadence. Never overlap attempts.
    if (this.#mode === "OPERATIONAL" && elapsed < INITIAL_WINDOW_MS &&
        elapsed + delay >= INITIAL_WINDOW_MS)
      this.#arm(INITIAL_WINDOW_MS - elapsed, () => this.#scheduleRetry());
    else this.#arm(Math.min(delay, this.#remaining()), () => this.#connect());
    this.#emit();
  }
}
