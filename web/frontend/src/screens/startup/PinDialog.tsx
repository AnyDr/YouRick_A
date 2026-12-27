import { useState } from "react";

export function PinDialog({pending,message,onSubmit,onClose,title="YORIK-A · Login",prompt="Enter six-digit Inspector PIN.",submitLabel="Login",onObserve}: {
  pending:boolean; message:string; onSubmit:(pin:string)=>void; onClose:()=>void; title?:string; prompt?:string; submitLabel?:string; onObserve?:()=>void;
}) {
  const [pin,setPin] = useState("");
  const add=(digit:string)=>{if(!pending)setPin(prev=>prev.length<6?prev+digit:prev);};
  function submit(){if(!pending&&pin.length===6){const value=pin;setPin("");onSubmit(value);}}
  return <div className="overlay" onClick={()=>{if(!pending)onClose();}}>
    <section className="dialog pin-dialog" role="dialog" aria-modal="true" aria-labelledby="pin-title" onClick={e=>e.stopPropagation()}
      onKeyDown={e=>{if(pending)return;if(/^[0-9]$/.test(e.key)){e.preventDefault();add(e.key);}else if(e.key==="Backspace"){e.preventDefault();setPin(p=>p.slice(0,-1));}else if(e.key==="Escape"){onClose();}}}>
      <header><h2 id="pin-title">{title}</h2><button type="button" aria-label="Cancel" disabled={pending} onClick={onClose}>×</button></header>
      <p>{prompt}</p>
      <div className="pin-dots" aria-label={pin.length+" of 6 digits entered"}>{Array.from({length:6},(_,i)=><span key={i} className={i<pin.length?"filled":""}/>)}</div>
      <div className="pin-keypad">
        {["1","2","3","4","5","6","7","8","9"].map(digit=><button type="button" key={digit} disabled={pending||pin.length===6} onClick={()=>add(digit)}>{digit}</button>)}
        <button type="button" disabled={pending||!pin} onClick={()=>setPin("")}>Clear</button>
        <button type="button" disabled={pending||pin.length===6} onClick={()=>add("0")}>0</button>
        <button type="button" aria-label="Delete last digit" disabled={pending||!pin} onClick={()=>setPin(p=>p.slice(0,-1))}>⌫</button>
      </div>
      {message&&<p role="status" className="pin-message">{message}</p>}
      <button type="button" className="pin-submit" disabled={pending||pin.length!==6} onClick={submit}>{pending?"Signing in…":submitLabel}</button>
      {onObserve&&<button type="button" className="pin-observe" disabled={pending} onClick={()=>{setPin("");onObserve();}}>Login as Observer</button>}
    </section>
  </div>;
}
