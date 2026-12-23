import {PinDialog} from "../startup/PinDialog";
import {requiresDeveloperPin,useDeveloperMaintenance} from "../../services/developerMaintenance";

// Developer grant is scoped to isolated Pi maintenance, not operational authority.
export function DeveloperAccessPreview({onClose,onPreview}:{onClose:()=>void;onPreview:()=>void}) {
  const {state,pending,message,authorize}=useDeveloperMaintenance();
  if(requiresDeveloperPin(state))return <div onClick={e=>e.stopPropagation()}>
    <PinDialog pending={pending} message={message} title="Developer Authorization" prompt="Enter separate six-digit Developer PIN."
      submitLabel="Unlock" onSubmit={authorize} onClose={onClose}/>
  </div>;
  return <div className="overlay developer-auth-overlay" onClick={e=>{e.stopPropagation();onClose();}}>
    <section className="dialog pin-dialog developer-auth" role="dialog" aria-modal="true" aria-labelledby="developer-auth-title" onClick={e=>e.stopPropagation()} onKeyDown={e=>{if(e.key==="Escape")onClose();}}>
      <header><h2 id="developer-auth-title">Developer Authorization</h2><button type="button" aria-label="Cancel" onClick={onClose}>×</button></header>
      <p>{state==="READY"?"Pi maintenance authorized.":pending?"Checking authorization…":"Developer maintenance unavailable."}</p>
      <button type="button" className="developer-preview-button" disabled={pending} onClick={onPreview}>{state==="READY"?"Open Developer Console":"Open TEST preview"}</button>
      <p className="developer-access-note">No operational role or control lease granted. Console controls remain TEST.</p>
    </section>
  </div>;
}
