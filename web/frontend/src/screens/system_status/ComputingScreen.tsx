import { useLiveGroup, type LiveGroupView } from "../../store/DataRuntimeProvider";
import { Card, Metric, Gauge, fmt, gib, difference, elapsed, Source } from "./StatusWidgets";
import { COMPUTING_IDS, STORAGE_IDS, liveNumber, liveString, liveObject, quality, combinedQuality, fieldText, serviceLabel } from "./livePresentation";

export function ComputingScreen() {
  const computing=useLiveGroup("computing",COMPUTING_IDS,1000);
  const storage=useLiveGroup("storage",STORAGE_IDS,5000);
  const c=computing.records,s=storage.records;
  const n=(id:string)=>liveNumber(c[id]),sn=(id:string)=>liveNumber(s[id]);
  const cpu=c["system.cpu.utilization"],coreRecord=c["system.cpu.cores"];
  const coreData=liveObject(coreRecord);
  const cores=Object.keys(coreData??{}).filter(key=>/^cpu[0-9]+$/.test(key)).sort((a,b)=>Number(a.slice(3))-Number(b.slice(3)));
  const ramTotal=n("system.memory.total"),ramFree=n("system.memory.available");
  const ramUsed=difference(ramTotal,ramFree),swapUsed=difference(n("system.memory.swap.total"),n("system.memory.swap.free"));
  const ramQuality=combinedQuality(c["system.memory.total"],c["system.memory.available"]);
  const swapQuality=combinedQuality(c["system.memory.swap.total"],c["system.memory.swap.free"]);
  const storageTotal=sn("system.storage.total"),storageUsed=sn("system.storage.used");
  const text=(id:string,value:string)=>fieldText(value,quality(c[id]));
  const load=liveObject(c["system.cpu.load_average"])?.["1m"];
  return <>
    <Source name={liveString(c["system.identity.model"])??"Computing source"} view={computing}/>
    <section className="system-grid" aria-label="Computing diagnostics">
      <Card title="Computing">
        <Gauge label="CPU load" value={liveNumber(cpu)} quality={quality(cpu)}/>
        <Metric label="Temperature">{text("system.cpu.temperature",fmt(n("system.cpu.temperature"),1," °C"))}</Metric>
        <Metric label="Cooling fan">{text("system.cooling.fan_speed",fmt(n("system.cooling.fan_speed"),0," RPM"))}</Metric>
        <Metric label="Uptime">{text("system.uptime",elapsed(n("system.uptime")))}</Metric>
        <Metric label="Load average (1 min)">{text("system.cpu.load_average",fmt(typeof load==="number"?load:null,2))}</Metric>
        <Metric label="Throttling / undervoltage"/>
      </Card>
      <Card title="Memory">
        <Gauge label="RAM used" value={ramUsed!==null&&ramTotal?100*ramUsed/ramTotal:null} quality={ramQuality}/>
        <Metric label="Used / total">{fieldText(gib(ramUsed)+" / "+gib(ramTotal),ramQuality)}</Metric>
        <Metric label="Available">{text("system.memory.available",gib(ramFree))}</Metric>
        <Metric label="Swap used / total">{fieldText(gib(swapUsed)+" / "+gib(n("system.memory.swap.total")),swapQuality)}</Metric>
      </Card>
      <Card title="CPU cores">
        {cores.length?cores.map(key=>{
          const v=coreData?.[key];return <Gauge key={key} label={"Core "+key.slice(3)} value={typeof v==="number"?v:null} quality={typeof v==="number"?quality(coreRecord):"UNKNOWN"}/>;
        }):<p className="muted">No core data · {quality(coreRecord)}</p>}
        <Metric label="Resource profile"/>
      </Card>
      <Card title="Storage">
        <Source name="Linux filesystem" view={storage}/>
        <Gauge label="System filesystem" value={storageTotal&&storageUsed!==null?100*storageUsed/storageTotal:null} quality={combinedQuality(s["system.storage.total"],s["system.storage.used"])}/>
        <Metric label="Free / total">{fieldText(gib(sn("system.storage.free"))+" / "+gib(storageTotal),combinedQuality(s["system.storage.free"],s["system.storage.total"]))}</Metric>
        <Metric label="Data volume">Not configured</Metric>
        <Metric label="NVMe SMART">Not available</Metric>
        <Metric label="Pending saves / exports"/>
      </Card>
      <ServiceMonitor view={computing}/>
    </section>
  </>;
}

export function ServiceMonitor({view}:{view:LiveGroupView}) {
  return <Card title="Service Monitor" className="span-full">
    <Metric label="Web Backend">{serviceLabel(view)}</Metric>
    <Metric label="SDH / SCH / SSM / SRM">Not integrated</Metric>
    <Metric label="Motion / Vision / Navigation">Not integrated</Metric>
  </Card>;
}
