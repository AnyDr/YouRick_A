// B.1 diagnostic transport only. Server monotonic timestamps are not browser clocks.
export const CAMERAS = ["CAM01","CAM02","CAM03","CAM04","CAM05"] as const;
export type CameraId = typeof CAMERAS[number];
export const VIDEO_PATH = "/api/v1/development/preview/CAM01/mjpeg";
export const STATUS_PATH = "/api/v1/development/preview/CAM01/status";
export const FRAME_AGE_MS = 500;
export const RETRY_MS = 1000;
const MAX_JPEG = 512 * 1024;
const MAX_CHUNK = 2 * (MAX_JPEG+4096);
const BOUNDARY = "--yorik-preview-frame";

export type VideoState = "CONNECTING"|"STREAMING"|"PAUSED"|"UNAVAILABLE"|"STALE"|"ERROR"|"AUTH_REQUIRED";
type Frame = { jpeg: Uint8Array<ArrayBuffer>; sequence: number; epoch: string };
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const decoder = new TextDecoder("ascii", {fatal:true});

// At most one input chunk and one bounded JPEG; no accumulated frame list.
export class MultipartReader {
  private chunk: Uint8Array = new Uint8Array(0);
  private offset = 0;
  private epoch: string|null = null;
  private sequence = 0;
  private reader: ReadableStreamDefaultReader<Uint8Array>;
  constructor(reader: ReadableStreamDefaultReader<Uint8Array>) {this.reader=reader;}
  private async fill() {
    while (this.offset >= this.chunk.length) {
      const result = await this.reader.read();
      if (result.done) return false;
      if (result.value.length > MAX_CHUNK) throw new Error("Oversized input chunk");
      this.chunk = result.value; this.offset = 0;
    }
    return true;
  }
  private async line(): Promise<string> {
    const out = new Uint8Array(256);
    let used = 0;
    while (await this.fill()) {
      const end = this.chunk.indexOf(10, this.offset);
      const stop = end < 0 ? this.chunk.length : end+1;
      const size = stop-this.offset;
      if (used+size > out.length) throw new Error("Oversized part header");
      out.set(this.chunk.subarray(this.offset,stop),used);
      used+=size;this.offset=stop;
      if(end>=0){
        if(used<2||out[used-2]!==13)throw new Error("Invalid line");
        return decoder.decode(out.subarray(0,used-2));
      }
    }
    throw new Error("Truncated stream");
  }
  private async exact(length:number) {
    const out = new Uint8Array(length);
    let used=0;
    while(used<length){
      if(!await this.fill())throw new Error("Truncated JPEG");
      const size=Math.min(length-used,this.chunk.length-this.offset);
      out.set(this.chunk.subarray(this.offset,this.offset+size),used);
      used+=size;this.offset+=size;
    }
    return out;
  }
  async next():Promise<Frame|null>{
    const boundary=await this.line();
    if(boundary===BOUNDARY+"--")return null;
    if(boundary!==BOUNDARY)throw new Error("Invalid boundary");
    const headers=new Map<string,string>();
    let ended=false;
    for(let i=0;i<12;i++){
      const line=await this.line();
      if(!line){ended=true;break;}
      const split=line.indexOf(":");
      if(split<=0)throw new Error("Invalid header");
      const key=line.slice(0,split).toLowerCase();
      if(headers.has(key))throw new Error("Duplicate header");
      headers.set(key,line.slice(split+1).trim());
    }
    const lengthText=headers.get("content-length")??"";
    const length=Number(lengthText), sequence=Number(headers.get("x-preview-sequence"));
    const worker=headers.get("x-worker-generation")??"", preview=headers.get("x-preview-generation")??"";
    const epoch=worker+":"+preview;
    if(!ended||headers.get("content-type")!=="image/jpeg"||!/^\d{1,6}$/.test(lengthText)
       ||length<4||length>MAX_JPEG||!Number.isSafeInteger(sequence)||sequence<=this.sequence
       ||!uuid.test(worker)||!uuid.test(preview)||(this.epoch!==null&&this.epoch!==epoch))
      throw new Error("Invalid frame metadata");
    const jpeg=await this.exact(length);
    if(jpeg[0]!==255||jpeg[1]!==216||jpeg[length-2]!==255||jpeg[length-1]!==217||await this.line()!=="")
      throw new Error("Invalid JPEG");
    this.sequence=sequence;this.epoch=epoch;
    return {jpeg,sequence,epoch};
  }
}

export function previewState(value:unknown):VideoState {
  switch(value){
    case "STREAMING":return "CONNECTING"; // readiness is not proof of a displayed frame
    case "CONNECTING":case "WAITING":return "CONNECTING";
    case "PAUSED":case "STALE":case "ERROR":return value;
    default:return "UNAVAILABLE";
  }
}
