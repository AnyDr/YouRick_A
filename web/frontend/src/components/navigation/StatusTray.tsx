import type { StatusTab } from "../../screens/system_status/StatusWidgets";
import { Unknown } from "../../screens/system_status/StatusWidgets";

export function StatusTray({ onStatus, onMenu }: { onStatus: (tab: StatusTab) => void; onMenu?: () => void }) {
  return <div className="status-tray" aria-label="Development status tray">
    <button onClick={()=>onStatus("Network")} type="button"><small>LINK</small><span>— %</span></button>
    {["DJI","A","B"].map(x=><button key={x} onClick={()=>onStatus("Power")} type="button"><small>{x}</small><span>— %</span></button>)}
    <button className="tray-sys" onClick={()=>onStatus("Events")} type="button"><small>SYS</small><Unknown/></button>
    <button onClick={()=>onStatus("Computing")} type="button"><small>MEM</small><span>—</span></button>
    <button onClick={()=>onStatus("Vision")} type="button"><small>CAM</small><span>— / 5</span></button>
    {onMenu && <><span className="tray-role">TEST</span><button type="button" aria-label="Menu" onClick={onMenu}><span className="menu-glyph">☰</span></button></>}
  </div>;
}
