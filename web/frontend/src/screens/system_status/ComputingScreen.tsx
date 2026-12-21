import { useEffect, useState, type ReactNode } from "react";
import { cpuPercent, readComputing, type ComputingSnapshot } from "../../services/computing";

const tabs = ["Overview", "Power", "Computing", "Motion", "Vision", "Navigation", "Peripherals", "Network", "Events"];
type View = { previous: ComputingSnapshot | null; current: ComputingSnapshot | null; stale: boolean };
const dash = "—";
const fmt = (v: number | null | undefined, decimals = 0, unit = "") =>
  typeof v === "number" && Number.isFinite(v) ? v.toFixed(decimals) + unit : dash;
const gib = (n: number | null | undefined) => n == null ? dash : fmt(n / 1073741824, 2, " GiB");
const difference = (total?: number | null, free?: number | null) =>
  total == null || free == null || free > total ? null : total - free;
function elapsed(seconds?: number | null) {
  if (seconds == null || !Number.isFinite(seconds)) return dash;
  const s = Math.floor(seconds);
  return [Math.floor(s / 3600), Math.floor(s % 3600 / 60), s % 60].map(n => String(n).padStart(2, "0")).join(":");
}
function Metric({ label, children }: { label: string; children: ReactNode }) {
  return <div className="metric"><span>{label}</span><strong>{children}</strong></div>;
}
function Gauge({ label, value }: { label: string; value: number | null }) {
  return <div className="gauge"><div><span>{label}</span><strong>{fmt(value, 0, "%")}</strong></div>
    <div className="gauge-track"><div style={{ width: value == null ? "0%" : value + "%" }}/></div></div>;
}

export function ComputingScreen({ onBack, onLogout }: { onBack: () => void; onLogout?: () => void }) {
  const [view, setView] = useState<View>({ previous: null, current: null, stale: true });
  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    let active: AbortController | undefined;
    async function check() {
      const controller = new AbortController();
      active = controller;
      const timeout = setTimeout(() => controller.abort(), 2500);
      try {
        const sample = await readComputing(controller.signal);
        if (!stopped) setView(v => ({ previous: v.stale ? null : v.current, current: sample, stale: false }));
      } catch {
        if (!stopped) setView(v => ({ ...v, stale: true, previous: null }));
      } finally {
        clearTimeout(timeout);
        if (!stopped) timer = setTimeout(check, 1000);
      }
    }
    void check();
    return () => { stopped = true; clearTimeout(timer); active?.abort(); };
  }, []);
  const c = view.current;
  const prev = view.previous;
  const cores = Object.keys(c?.cpu_times ?? {}).filter(key => key !== "cpu").sort((a,b) => Number(a.slice(3)) - Number(b.slice(3)));
  const total = cpuPercent(prev?.cpu_times.cpu, c?.cpu_times.cpu);
  const ramUsed = difference(c?.memory.total_bytes, c?.memory.available_bytes);
  const swapUsed = difference(c?.memory.swap_total_bytes, c?.memory.swap_free_bytes);
  return <main className="system-screen">
    <header className="system-top"><button onClick={onBack} type="button" aria-label="Return to startup">‹ Back</button>
      <h1>System Status</h1><span className="preview-tag">DEVELOPMENT</span>{onLogout && <button type="button" onClick={onLogout}>Logout</button>}</header>
    <nav className="system-tabs" aria-label="System Status tabs">{tabs.map(tab => <button key={tab} type="button" disabled={tab !== "Computing"} aria-current={tab === "Computing" ? "page" : undefined} title={tab === "Computing" ? undefined : "Not implemented"}>{tab}</button>)}</nav>
    <div className="system-source"><span>{c ? c.model ?? "Linux host" : "Computing source"}</span><strong className={view.stale ? "source-stale" : "source-live"}>{view.stale ? c ? "STALE · last sample" : "WAITING FOR DATA" : "LIVE · OS"}</strong></div>
    <section className={"system-grid" + (view.stale ? " stale-grid" : "")} aria-label="Computing diagnostics">
      <article className="system-card"><h2>Computing</h2>
        <Metric label="CPU load">{fmt(total, 0, "%")}</Metric>
        <Metric label="Temperature">{fmt(c?.temperature_c, 1, " °C")}</Metric>
        <Metric label="Cooling fan">{fmt(c?.fan_rpm, 0, " RPM")}</Metric>
        <Metric label="Uptime">{elapsed(c?.uptime_seconds)}</Metric>
        <Metric label="Load average (1 min)">{fmt(c?.load_average?.[0], 2)}</Metric>
      </article>
      <article className="system-card"><h2>Memory</h2>
        <Gauge label="RAM used" value={ramUsed != null && c?.memory.total_bytes ? 100*ramUsed/c.memory.total_bytes : null}/>
        <Metric label="Used / total">{gib(ramUsed)} / {gib(c?.memory.total_bytes)}</Metric>
        <Metric label="Available">{gib(c?.memory.available_bytes)}</Metric>
        <Metric label="Swap used / total">{gib(swapUsed)} / {gib(c?.memory.swap_total_bytes)}</Metric>
      </article>
      <article className="system-card"><h2>CPU cores</h2>
        {cores.length ? cores.map(key => <Gauge key={key} label={"Core " + key.slice(3)} value={cpuPercent(prev?.cpu_times[key], c?.cpu_times[key])}/>) : <p className="muted">No core data</p>}
      </article>
      <article className="system-card"><h2>Storage</h2>
        <Gauge label="System filesystem" value={c?.system_storage?.total_bytes ? 100*c.system_storage.used_bytes/c.system_storage.total_bytes : null}/>
        <Metric label="Free / total">{gib(c?.system_storage?.free_bytes)} / {gib(c?.system_storage?.total_bytes)}</Metric>
        <Metric label="Data volume">Not configured</Metric>
        <Metric label="NVMe SMART">Not available</Metric>
      </article>
    </section>
    <footer className="system-footer"><span>OS sample UTC: {c?.sample_time ? c.sample_time.slice(0,19).replace("T"," ") : dash}</span><span>Read-only preview · No robot control</span></footer>
  </main>;
}
