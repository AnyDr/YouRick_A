import { cpuPercent, type ComputingSnapshot } from "../../services/computing";
import { Card, Metric, Gauge, fmt, gib, difference, elapsed, Source, type SampleView } from "./StatusWidgets";

export function ComputingScreen({ view }: { view: SampleView<ComputingSnapshot> }) {
  const c = view.current;
  const prev = view.previous;
  const cores = Object.keys(c?.cpu_times ?? {}).filter(key => key !== "cpu").sort((a,b) => Number(a.slice(3)) - Number(b.slice(3)));
  const total = cpuPercent(prev?.cpu_times.cpu, c?.cpu_times.cpu);
  const ramUsed = difference(c?.memory.total_bytes, c?.memory.available_bytes);
  const swapUsed = difference(c?.memory.swap_total_bytes, c?.memory.swap_free_bytes);
  return <>
    <Source name={c?.model ?? "Computing source"} view={view}/>
    <section className={"system-grid" + (view.stale ? " stale-grid" : "")} aria-label="Computing diagnostics">
      <Card title="Computing">
        <Gauge label="CPU load" value={total}/>
        <Metric label="Temperature">{fmt(c?.temperature_c, 1, " °C")}</Metric>
        <Metric label="Cooling fan">{fmt(c?.fan_rpm, 0, " RPM")}</Metric>
        <Metric label="Uptime">{elapsed(c?.uptime_seconds)}</Metric>
        <Metric label="Load average (1 min)">{fmt(c?.load_average?.[0], 2)}</Metric>
        <Metric label="Throttling / undervoltage"/>
      </Card>
      <Card title="Memory">
        <Gauge label="RAM used" value={ramUsed != null && c?.memory.total_bytes ? 100*ramUsed/c.memory.total_bytes : null}/>
        <Metric label="Used / total">{gib(ramUsed)} / {gib(c?.memory.total_bytes)}</Metric>
        <Metric label="Available">{gib(c?.memory.available_bytes)}</Metric>
        <Metric label="Swap used / total">{gib(swapUsed)} / {gib(c?.memory.swap_total_bytes)}</Metric>
      </Card>
      <Card title="CPU cores">
        {cores.length ? cores.map(key => <Gauge key={key} label={"Core " + key.slice(3)} value={cpuPercent(prev?.cpu_times[key], c?.cpu_times[key])}/>) : <p className="muted">No core data</p>}
        <Metric label="Resource profile"/>
      </Card>
      <Card title="Storage">
        <Gauge label="System filesystem" value={c?.system_storage?.total_bytes ? 100*c.system_storage.used_bytes/c.system_storage.total_bytes : null}/>
        <Metric label="Free / total">{gib(c?.system_storage?.free_bytes)} / {gib(c?.system_storage?.total_bytes)}</Metric>
        <Metric label="Data volume">Not configured</Metric>
        <Metric label="NVMe SMART">Not available</Metric>
        <Metric label="Pending saves / exports"/>
      </Card>
      <ServiceMonitor view={view}/>
    </section>
  </>;
}


export function ServiceMonitor({view}:{view:SampleView<ComputingSnapshot>}) {
  return <Card title="Service Monitor" className="span-full">
    <Metric label="Web Backend">{view.current ? (view.stale ? "STALE · last sample" : "Preview · reachable") : "Waiting for data"}</Metric>
    <Metric label="SDH / SCH / SSM / SRM">Not integrated</Metric>
    <Metric label="Motion / Vision / Navigation">Not integrated</Metric>
  </Card>;
}
