// Browser boundary for the existing Python protocol 1.0; no socket, Store or
// authority ownership. Payload/domain validation remains with each consumer.
export const PROTOCOL_VERSION = "1.0";
export const MAX_MESSAGE_BYTES = 512 * 1024;
export const MAX_DELTA_BYTES = 64 * 1024;
export const MAX_STATE_REQUEST_BYTES = 4 * 1024;
const MAX_INTERVAL_MS = 2147483647;
// The current Preview envelopes are shallow; bound client-side structural work.
const MAX_JSON_DEPTH = 64;
const REST_TYPES = ["rest.info", "rest.registry"] as const;
const SERVER_TYPES = ["state.hello", "state.subscription", "state.snapshot", "state.delta",
  "state.event", "state.heartbeat", "state.error"] as const;
export type RestType = typeof REST_TYPES[number];
export type StateServerType = typeof SERVER_TYPES[number];
type ObjectPayload = Record<string, unknown>;
type Envelope<T> = { version: string; type: T; payload: ObjectPayload };
export type RestEnvelope = Envelope<RestType>;
export type StateEnvelope = Envelope<StateServerType> & { stream_id: string; seq: number };
export type StateRequest =
  | { type: "state.subscribe"; payload: {group: string; interval_ms: number | null; request_id?: string} }
  | { type: "state.unsubscribe"; payload: {group: string; request_id?: string} }
  | { type: "state.resync"; payload: {request_id: string} };

export type ProtocolErrorCode = "INVALID_MESSAGE" | "UNSUPPORTED_VERSION" | "UNSUPPORTED_TYPE" |
  "MESSAGE_TOO_LARGE" | "INVALID_REQUEST" | "HELLO_REQUIRED" | "UNEXPECTED_HELLO" |
  "STREAM_MISMATCH" | "SEQUENCE_GAP";

export class ProtocolError extends Error {
  readonly code: ProtocolErrorCode;
  constructor(code: ProtocolErrorCode) { super(code); this.code = code; this.name = "ProtocolError"; }
}
const fail = (code: ProtocolErrorCode): never => { throw new ProtocolError(code); };
const object = (v: unknown): v is ObjectPayload => v !== null && typeof v === "object" && !Array.isArray(v);
const own = (v: object, key: string): boolean => Object.prototype.hasOwnProperty.call(v, key);
const positive = (v: unknown): v is number => typeof v === "number" && Number.isSafeInteger(v) && v > 0;
const validId = (v: unknown): v is string => typeof v === "string" && v.length > 0 &&
  v.length <= 128 && !/[^\x21-\x7e]/.test(v);

// TextEncoder substitutes malformed surrogate pairs. Validate explicitly for
// Safari versions without String.isWellFormed(), matching Python's strict UTF-8.
function wellFormed(s: string): boolean {
  for (let i = 0; i < s.length; i++) {
    const n = s.charCodeAt(i);
    if (n >= 0xd800 && n <= 0xdbff) {
      const next = s.charCodeAt(++i);
      if (!(next >= 0xdc00 && next <= 0xdfff)) return false;
    } else if (n >= 0xdc00 && n <= 0xdfff) return false;
  }
  return true;
}
const utf8Size = (text: string): number => new TextEncoder().encode(text).length;
const whitespace = (c: string): boolean => c === " " || c === "\n" || c === "\r" || c === "\t";

// JSON.parse owns grammar and value construction. A linear lexical pass over
// already valid JSON adds checks lost by parsing: duplicate keys (including
// escaped aliases), escaped surrogates, unsafe integer tokens and seq's integer
// spelling. No reviver, alternate JSON parser or persistent history is needed.
function validateLexemes(text: string): void {
  const keys: (Set<string> | null)[] = [];
  let seqAt = -1;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === "{" || c === "[") {
      if (keys.length >= MAX_JSON_DEPTH) fail("INVALID_MESSAGE");
      keys.push(c === "{" ? new Set() : null);
    }
    else if (c === "}" || c === "]") keys.pop();
    else if (c === '"') {
      const start = i++;
      while (text[i] !== '"') {
        if (text[i] === "\\") i++;
        i++;
      }
      const token = text.slice(start, i + 1);
      const value: string = token.includes("\\") ? JSON.parse(token) : token.slice(1, -1);
      if (!wellFormed(value)) fail("INVALID_MESSAGE");
      let next = i + 1;
      while (next < text.length && whitespace(text[next])) next++;
      if (text[next] === ":") {
        const scope = keys[keys.length - 1];
        if (!scope || scope.has(value)) fail("INVALID_MESSAGE");
        scope!.add(value);
        if (keys.length === 1 && value === "seq") {
          seqAt = next + 1;
          while (seqAt < text.length && whitespace(text[seqAt])) seqAt++;
        }
      }
    } else if (c === "-" || (c >= "0" && c <= "9")) {
      const start = i;
      while (i + 1 < text.length && /[0-9.eE+\-]/.test(text[i + 1])) i++;
      const token = text.slice(start, i + 1), value = Number(token);
      const integerToken = !/[.eE]/.test(token);
      if (!Number.isFinite(value) || (integerToken && !Number.isSafeInteger(value)) ||
          (start === seqAt && !integerToken)) fail("INVALID_MESSAGE");
    }
  }
}

function decode(text: unknown, types: readonly string[], state: boolean): Envelope<string> {
  if (typeof text !== "string") return fail("INVALID_MESSAGE");
  if (text.length > MAX_MESSAGE_BYTES) return fail("MESSAGE_TOO_LARGE");
  if (!wellFormed(text)) return fail("INVALID_MESSAGE");
  const size = utf8Size(text);
  if (size > MAX_MESSAGE_BYTES) return fail("MESSAGE_TOO_LARGE");
  let raw: unknown;
  try { raw = JSON.parse(text); }
  catch { return fail("INVALID_MESSAGE"); }
  validateLexemes(text);
  if (!object(raw)) return fail("INVALID_MESSAGE");
  const version = raw.version;
  // JS $ can match before a trailing newline; verify the entire match.
  const match = typeof version === "string" ? /^1\.(0|[1-9][0-9]*)$/.exec(version) : null;
  if (!own(raw, "version") || !match || match[0] !== version) return fail("UNSUPPORTED_VERSION");
  if (!own(raw, "type") || typeof raw.type !== "string" || !types.includes(raw.type))
    return fail("UNSUPPORTED_TYPE");
  if (!own(raw, "payload") || !object(raw.payload)) return fail("INVALID_MESSAGE");
  if (state ? (!own(raw, "stream_id") || !validId(raw.stream_id) || !own(raw, "seq") || !positive(raw.seq))
    : own(raw, "stream_id") || own(raw, "seq")) return fail("INVALID_MESSAGE");
  if (raw.type === "state.delta" && size > MAX_DELTA_BYTES) return fail("MESSAGE_TOO_LARGE");
  return raw as Envelope<string>;
}

// REST bootstrap is explicit: the response must match the requested endpoint.
export function decodeRestMessage(text: unknown, expected: RestType): RestEnvelope {
  if (!REST_TYPES.includes(expected)) return fail("UNSUPPORTED_TYPE");
  return decode(text, [expected], false) as RestEnvelope;
}
export function decodeStateMessage(text: unknown): StateEnvelope {
  return decode(text, SERVER_TYPES, true) as StateEnvelope;
}

// Only the three read-only client requests are constructible. Rebuild the
// payload from validated primitives, so no extra command/sequence can leak in.
export function encodeStateRequest(streamId: string, request: StateRequest): string {
  if (!validId(streamId)) return fail("INVALID_MESSAGE");
  if (!object(request) || !object(request.payload)) return fail("INVALID_REQUEST");
  const p: ObjectPayload = request.payload, kind = request.type;
  if (kind !== "state.subscribe" && kind !== "state.unsubscribe" && kind !== "state.resync")
    return fail("UNSUPPORTED_TYPE");
  const fields = kind === "state.resync" ? ["request_id"] : kind === "state.subscribe"
    ? ["group", "interval_ms", "request_id"] : ["group", "request_id"];
  if (Object.keys(p).some(key => !fields.includes(key))) return fail("INVALID_REQUEST");
  const payload: ObjectPayload = {};
  if (kind !== "state.resync") {
    if (!own(p, "group") || !validId(p.group)) return fail("INVALID_REQUEST");
    payload.group = p.group;
  }
  if (kind === "state.subscribe") {
    const interval = p.interval_ms;
    if (!own(p, "interval_ms") || (interval !== null && (!positive(interval) || interval > MAX_INTERVAL_MS)))
      return fail("INVALID_REQUEST");
    payload.interval_ms = interval;
  }
  if (kind === "state.resync" || own(p, "request_id")) {
    if (!own(p, "request_id") || !validId(p.request_id)) return fail("INVALID_REQUEST");
    payload.request_id = p.request_id;
  }
  const text = JSON.stringify({version: PROTOCOL_VERSION, type: kind, payload, stream_id: streamId});
  if (utf8Size(text) > MAX_STATE_REQUEST_BYTES) return fail("MESSAGE_TOO_LARGE");
  return text;
}

export type StreamCursor = Readonly<{streamId: string; seq: number}>;
// Caller commits the returned cursor only after its context/payload checks.
// A gap never advances the prior cursor; C04.02/.03 own recovery policy.
export function advanceStateSequence(previous: StreamCursor | null, message: StateEnvelope): StreamCursor {
  if (previous === null) {
    if (message.type !== "state.hello" || message.seq !== 1) return fail("HELLO_REQUIRED");
  } else {
    if (message.stream_id !== previous.streamId) return fail("STREAM_MISMATCH");
    if (message.type === "state.hello") return fail("UNEXPECTED_HELLO");
    if (message.seq !== previous.seq + 1) return fail("SEQUENCE_GAP");
  }
  return Object.freeze({streamId: message.stream_id, seq: message.seq});
}

export type ControlEnvelope = Envelope<"control.hello"|"control.snapshot"|"control.update"|"control.liveness"|"control.receipt"|"control.configuration.receipt"|"control.power.receipt"|"control.motion.clock"|"control.motion.receipt"|"control.motion.speed.receipt"|"control.motion.fault.receipt"> & {stream_id:string;seq:number};
export function decodeControlMessage(text:unknown):ControlEnvelope {
  if(typeof text!=="string"||utf8Size(text)>MAX_STATE_REQUEST_BYTES)return fail("INVALID_MESSAGE");
  return decode(text,["control.hello","control.snapshot","control.update","control.liveness","control.receipt","control.configuration.receipt","control.power.receipt","control.motion.clock","control.motion.receipt","control.motion.speed.receipt","control.motion.fault.receipt"],true) as ControlEnvelope;
}
