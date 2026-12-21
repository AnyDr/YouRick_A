// The current backend has development-session authentication, not role elevation.
// Render the approved authorization layout without collecting or verifying a PIN.
export function DeveloperAccessPreview({onClose,onPreview}:{onClose:()=>void;onPreview:()=>void}) {
  return <div className="overlay developer-auth-overlay" onClick={e=>{e.stopPropagation();onClose();}}>
    <section className="dialog pin-dialog developer-auth" role="dialog" aria-modal="true" aria-labelledby="developer-auth-title" onClick={e=>e.stopPropagation()} onKeyDown={e=>{if(e.key==="Escape")onClose();}}>
      <header><h2 id="developer-auth-title">Developer Authorization</h2><button type="button" aria-label="Cancel" onClick={onClose}>×</button></header>
      <p>Six-digit Developer PIN</p>
      <div className="pin-dots" aria-label="Authorization unavailable">{Array.from({length:6},(_,i)=><span key={i}/>)}</div>
      <div className="pin-keypad" aria-label="PIN keypad unavailable">
        {["1","2","3","4","5","6","7","8","9","Clear","0","⌫"].map(digit=><button type="button" key={digit} disabled>{digit}</button>)}
      </div>
      <button type="button" className="pin-submit" disabled>Unlock</button>
      <p className="pin-message">Developer authorization is not connected.</p>
      <button type="button" className="developer-preview-button" onClick={onPreview}>Open TEST preview</button>
      <p className="developer-access-note">Read-only layout preview. No Developer role or control access.</p>
    </section>
  </div>;
}
