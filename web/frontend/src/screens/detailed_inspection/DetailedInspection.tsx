import {useDataRuntime} from "../../store/DataRuntimeProvider";
import { GesturePad } from "../../components/controls/PreviewControls";
import backdrop from "../../assets/test-detail.svg";

type Props={zoom:number;onZoom:(value:number)=>void;onLighting:()=>void;onClose:()=>void;onViewSample:()=>void};

export function DetailedInspection({zoom,onZoom,onLighting,onClose,onViewSample}:Props) {
  const {sessionState,control}=useDataRuntime();
  const blocked=sessionState.state!=="LOCAL_PREVIEW"&&(!control.view?.owned||control.view.link_warning);
  const generation=control.view?.generation;
  return <main className="main-hud working-screen detail-hud">
    <div className="test-camera-frame"><img src={backdrop} alt="Illustrative blade surface, not live video" draggable={false}/>
      <div className="test-reticle" aria-hidden="true"><span/><i/></div>
      <button type="button" className="camera-test-label sample-view-link" onClick={onViewSample}>TEST · View sample photo</button>
    </div>
    <div className="slow-drive">SLOW DRIVE</div>
    <div className="detail-top">
      <span className="detail-af" title="Autofocus state unavailable">AF?</span>
      <button className="hud-outline-action" type="button" disabled={blocked} onClick={onLighting} aria-label="Lighting control">
        <svg viewBox="0 0 32 32" aria-hidden="true"><path d="M12 23c0-4-5-5-5-11a9 9 0 0 1 18 0c0 6-5 7-5 11ZM12 26h8M14 29h4M16 1v2M3 5l3 3M29 5l-3 3M1 14h3M28 14h3"/></svg>
      </button>
      <button className="hud-outline-action" type="button" onClick={onClose} aria-label="Close detailed inspection">
        <svg viewBox="0 0 32 32" aria-hidden="true"><path d="M8 8l16 16M24 8L8 24"/></svg>
      </button>
    </div>
    <button className="detail-shutter" type="button" disabled title="Camera and original storage unavailable" aria-label="Capture unavailable">
      <svg viewBox="0 0 32 32" aria-hidden="true"><path d="M5 8h5l2-3h8l2 3h7v21H3V8Z"/><circle cx="16" cy="18" r="7"/></svg>
    </button>
    <label className="detail-zoom">
      <span>10×</span>
      <div className="detail-zoom-track"><input key={generation} disabled={blocked} type="range" min={1} max={10} step={0.1} value={zoom}
        onChange={e=>{if(!blocked)onZoom(Number(e.currentTarget.value));}} aria-label="Test optical zoom request"/></div>
      <span>1×</span>
      <strong>{zoom.toFixed(1)}×</strong><small>TEST target</small><small>Actual —×</small>
    </label>
    <div className="motion-anchor"><GesturePad key={generation} kind="motion" disabled={blocked}/></div>
    <div className="ptz-anchor"><GesturePad key={generation} kind="ptz" disabled={blocked}/></div>
    <div className="slide-anchor"><GesturePad key={generation} kind="slide" disabled={blocked}/></div>
  </main>;
}
