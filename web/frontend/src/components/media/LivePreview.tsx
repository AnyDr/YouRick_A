import {useLayoutEffect,useRef,useState} from "react";
import {CAMERAS, type CameraId, type VideoState, FRAME_AGE_MS, RETRY_MS, MultipartReader,
  VIDEO_PATH, STATUS_PATH, previewState} from "../../services/previewVideo";

const LABELS:Record<VideoState,string> = {
  CONNECTING:"CONNECTING", STREAMING:"LIVE", PAUSED:"CAPTURE PAUSE",
  UNAVAILABLE:"UNAVAILABLE", STALE:"SIGNAL LOST", ERROR:"VIDEO ERROR", AUTH_REQUIRED:"AUTH REQUIRED",
};

// Image load is fenced and cancellable even when the browser decoder is slow.
function loadImage(url:string,signal:AbortSignal):Promise<HTMLImageElement>{
  return new Promise((resolve,reject)=>{
    const image=new Image();
    const clean=()=>{image.onload=null;image.onerror=null;signal.removeEventListener("abort",abort);};
    const abort=()=>{clean();image.src="";reject(new Error("Image cancelled"));};
    image.onload=()=>{clean();resolve(image);};
    image.onerror=()=>{clean();reject(new Error("JPEG decode failed"));};
    if(signal.aborted){abort();return;}
    signal.addEventListener("abort",abort,{once:true});
    image.src=url;
  });
}

export function CameraFeed({camera,enabled,live=false,sourceLabel}:{camera:CameraId;enabled:boolean;live?:boolean;sourceLabel?:string}){
  const canvas=useRef<HTMLCanvasElement>(null);
  const [state,setState]=useState<VideoState>("UNAVAILABLE");
  useLayoutEffect(()=>{
    const element=canvas.current;
    if(!element)return;
    const context=element.getContext("2d",{alpha:false});
    if(!context)return;
    const target:HTMLCanvasElement=element,ctx:CanvasRenderingContext2D=context;
    let disposed=false, controller:AbortController|null=null, retry:ReturnType<typeof setTimeout>|undefined;
    let deadline:ReturnType<typeof setTimeout>|undefined, pendingURL:string|null=null;
    const clear=()=>{ctx.clearRect(0,0,target.width,target.height);target.style.visibility="hidden";};
    const cancel=()=>{
      controller?.abort();controller=null;
      clearTimeout(retry);clearTimeout(deadline);
      if(pendingURL){URL.revokeObjectURL(pendingURL);pendingURL=null;}
      clear();
    };
    const show=(next:VideoState)=>{if(!disposed)setState(next);};
    const schedule=()=>{if(!disposed&&enabled&&camera==="CAM01"&&!document.hidden)retry=setTimeout(run,RETRY_MS);};
    async function run(){
      if(disposed||!enabled||camera!=="CAM01"||document.hidden)return;
      const own=new AbortController();controller=own;
      const current=()=>!disposed&&controller===own&&!own.signal.aborted;
      const arm=(ms:number)=>{clearTimeout(deadline);deadline=setTimeout(()=>{if(current()){cancel();show("STALE");schedule();}},ms);};
      let reader:ReadableStreamDefaultReader<Uint8Array>|null=null;
      let next:VideoState="UNAVAILABLE", retryAllowed=true;
      try{
        arm(3000);
        if(!live){
        const status=await fetch(STATUS_PATH,{signal:own.signal,cache:"no-store",credentials:"same-origin"});
        if(status.status===401||status.status===403){next="AUTH_REQUIRED";retryAllowed=false;return;}
        if(!status.ok)throw new Error("Status unavailable");
        const observation=await status.json();
        if(!current())return;
        if(observation.camera_id!=="CAM01"||observation.namespace!=="BENCH")throw new Error("Wrong source");
        next=previewState(observation.state);
        if(observation.state!=="STREAMING")return;
        }
        show("CONNECTING");
        const response=await fetch(VIDEO_PATH,{signal:own.signal,cache:"no-store",credentials:"same-origin"});
        if(response.status===401||response.status===403){next="AUTH_REQUIRED";retryAllowed=false;return;}
        if(!response.ok||!response.body)return;
        if(response.headers.get("content-type")!=="multipart/x-mixed-replace; boundary=yorik-preview-frame")
          throw new Error("Wrong video type");
        reader=response.body.getReader();
        const multipart=new MultipartReader(reader);
        arm(FRAME_AGE_MS);
        while(current()){
          const frame=await multipart.next();
          if(!frame||!current())break;
          const received=performance.now();
          const url=URL.createObjectURL(new Blob([frame.jpeg],{type:"image/jpeg"}));
          pendingURL=url;
          try{
            const image=await loadImage(url,own.signal);
            if(!current()||performance.now()-received>=FRAME_AGE_MS)break;
            if(image.naturalWidth!==640||image.naturalHeight!==360)throw new Error("Wrong geometry");
            ctx.drawImage(image,0,0,640,360);
            target.style.visibility="visible";
            show("STREAMING");
            // Expire based on complete receipt, never decode completion or an unchanged frame.
            arm(Math.max(0,FRAME_AGE_MS-(performance.now()-received)));
          }finally{
            URL.revokeObjectURL(url);
            if(pendingURL===url)pendingURL=null;
          }
        }
        next="STALE";
      }catch{
        next="STALE";
      }finally{
        if(controller===own){
          clearTimeout(deadline);
          own.abort();controller=null;clear();
          show(next);
          if(retryAllowed)schedule();
        }
        // Abort the network before releasing the reader, even on a bad header.
        own.abort();
        if(reader){void reader.cancel().catch(()=>{});reader.releaseLock();}
      }
    }
    const visibility=()=>{cancel();show("UNAVAILABLE");if(!document.hidden&&enabled&&camera==="CAM01"){show("CONNECTING");void run();}};
    clear();
    if(enabled&&camera==="CAM01"&&!document.hidden){show("CONNECTING");void run();}else show("UNAVAILABLE");
    document.addEventListener("visibilitychange",visibility);
    return ()=>{disposed=true;document.removeEventListener("visibilitychange",visibility);cancel();};
  },[camera,enabled,live]);
  return <div className="live-camera-frame">
    <canvas ref={canvas} width={640} height={360} aria-label={camera+" diagnostic video"}/>
    {state!=="STREAMING"&&<div className="live-camera-empty" role="status">{!enabled&&sourceLabel?sourceLabel:LABELS[state]}</div>}
    <div className="live-camera-label">{camera} · {live?"LIVE SOURCE":"BENCH"} · {!enabled&&sourceLabel?sourceLabel:LABELS[state]}</div>
  </div>;
}

export function LivePreview({enabled}:{enabled:boolean}){
  const [camera,setCamera]=useState<CameraId>("CAM01");
  return <>
    <CameraFeed key={camera} camera={camera} enabled={enabled}/>
    <div className="live-camera-selector" aria-label="Select camera">
      {CAMERAS.map(id=><button type="button" key={id} aria-pressed={id===camera}
        title={id==="CAM01"?"Bench camera":"Unavailable — not connected"}
        onClick={()=>setCamera(id)}>{id}{id!=="CAM01"&&<small>UNAVAILABLE</small>}</button>)}
    </div>
  </>;
}
