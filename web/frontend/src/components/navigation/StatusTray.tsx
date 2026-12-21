import type { StatusTab } from "../../screens/system_status/StatusWidgets";
import { Unknown } from "../../screens/system_status/StatusWidgets";

type Icon = "wifi" | "battery" | "sys" | "camera" | "memory" | "audio" | "menu";
function TrayIcon({kind}: {kind:Icon}) {
  if(kind==="battery") return <svg viewBox="0 0 42 24" aria-hidden="true" className="tray-battery-icon"><rect x="1" y="3" width="36" height="18" rx="3"/><path d="M37 9h3v6h-3"/><text x="19" y="16" textAnchor="middle" fill="currentColor" stroke="none" fontSize="12">—</text></svg>;
  return <svg viewBox="0 0 24 24" aria-hidden="true">
    {kind==="wifi"&&<><path d="M2 9a16 16 0 0 1 20 0M6 13a10 10 0 0 1 12 0M10 17a3 3 0 0 1 4 0"/><circle cx="12" cy="21" r="1" fill="currentColor" stroke="none"/></>}
    {kind==="sys"&&<><path d="M12 2 23 21H1Z"/><text x="12" y="18" textAnchor="middle" fill="currentColor" stroke="none" fontSize="12">?</text></>}
    {kind==="camera"&&<><path d="M3 7h5l2-3h4l2 3h5v13H3Z"/><circle cx="12" cy="13" r="4"/></>}
    {kind==="memory"&&<><path d="M3 12 6 4h12l3 8v8H3ZM3 12h18"/><text x="12" y="11" textAnchor="middle" fill="currentColor" stroke="none" fontSize="8">?</text><path d="M16 16h2"/></>}
    {kind==="audio"&&<><path d="M2 9h4l6-5v16l-6-5H2ZM15 9q5 3 0 6M18 5q8 7 0 14"/></>}
    {kind==="menu"&&<path d="M3 5h18M3 12h18M3 19h18"/>}
  </svg>;
}

export function StatusTray({ onStatus, onMenu, compact = false }: { onStatus: (tab: StatusTab) => void; onMenu?: () => void; compact?:boolean }) {
  // The compact design is validated on HUD-02 first; other screens keep their existing layout.
  if(compact) return <div className="status-tray compact-tray" aria-label="Development status tray">
    <button onClick={()=>onStatus("Network")} type="button" aria-label="Wi-Fi quality unknown"><TrayIcon kind="wifi"/><span>—%</span></button>
    {["DJI","A","B"].map(x=><button key={x} onClick={()=>onStatus("Power")} type="button" aria-label={x+" battery charge unknown"}><TrayIcon kind="battery"/><span>{x}</span></button>)}
    <span className="tray-icon-only" aria-label="Terminal battery charge unknown"><TrayIcon kind="battery"/><span>TERM</span></span>
    <button className="tray-sys" onClick={()=>onStatus("Events")} type="button" aria-label="System state unknown"><TrayIcon kind="sys"/><span>SYS</span></button>
    <button onClick={()=>onStatus("Vision")} type="button" aria-label="Camera availability unknown"><TrayIcon kind="camera"/><span>—/5</span></button>
    <button onClick={()=>onStatus("Computing")} type="button" aria-label="Storage state unknown"><TrayIcon kind="memory"/><span>MEM</span></button>
    <span className="tray-icon-only" aria-label="Audio state unknown"><TrayIcon kind="audio"/></span>
    {onMenu && <><span className="tray-role">TEST</span><button type="button" aria-label="Menu" onClick={onMenu}><TrayIcon kind="menu"/></button></>}
  </div>;
  return <div className="status-tray" aria-label="Development status tray">
    <button onClick={()=>onStatus("Network")} type="button"><small>LINK</small><span>— %</span></button>
    {["DJI","A","B"].map(x=><button key={x} onClick={()=>onStatus("Power")} type="button"><small>{x}</small><span>— %</span></button>)}
    <button className="tray-sys" onClick={()=>onStatus("Events")} type="button"><small>SYS</small><Unknown/></button>
    <button onClick={()=>onStatus("Computing")} type="button"><small>MEM</small><span>—</span></button>
    <button onClick={()=>onStatus("Vision")} type="button"><small>CAM</small><span>— / 5</span></button>
    {onMenu && <><span className="tray-role">TEST</span><button type="button" aria-label="Menu" onClick={onMenu}><span className="menu-glyph">☰</span></button></>}
  </div>;
}
