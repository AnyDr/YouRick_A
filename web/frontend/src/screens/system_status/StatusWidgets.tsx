import type { ReactNode } from "react";
import type { LiveGroupView } from "../../store/DataRuntimeProvider";
import { fieldText, groupLabel, groupReceivedTime, type FieldQuality } from "./livePresentation";

export const tabs = ["Overview", "Power", "Computing", "Motion", "Vision", "Navigation", "Peripherals", "Network", "Events"] as const;
export type StatusTab = typeof tabs[number];
export const dash = "—";
export const fmt = (v: number | null | undefined, decimals = 0, unit = "") =>
  typeof v === "number" && Number.isFinite(v) ? v.toFixed(decimals) + unit : dash;
export const gib = (n: number | null | undefined) => n == null ? dash : fmt(n / 1073741824, 2, " GiB");
export const difference = (total?: number | null, free?: number | null) =>
  total == null || free == null || free > total ? null : total - free;
export function elapsed(seconds?: number | null) {
  if (seconds == null || !Number.isFinite(seconds)) return dash;
  const s = Math.floor(seconds);
  return [Math.floor(s / 3600), Math.floor(s % 3600 / 60), s % 60].map(n => String(n).padStart(2, "0")).join(":");
}
export function Metric({ label, children }: { label: string; children?: ReactNode }) {
  return <div className="metric"><span>{label}</span><strong>{children ?? dash}</strong></div>;
}
export function Metrics({ rows }: { rows: (string | [string, ReactNode])[] }) {
  return <>{rows.map(row => typeof row === "string" ? <Metric key={row} label={row}/> :
    <Metric key={row[0]} label={row[0]}>{row[1]}</Metric>)}</>;
}
export function Card({ title, children, className = "" }: { title: string; children: ReactNode; className?: string }) {
  return <article className={"system-card " + className}><h2>{title}</h2>{children}</article>;
}
export function Gauge({ label, value, quality }: { label: string; value: number | null; quality?:FieldQuality }) {
  return <div className="gauge"><div><span>{label}</span><strong>{quality?fieldText(fmt(value,0,"%"),quality):fmt(value,0,"%")}</strong></div>
    <div className={"gauge-track" + (value == null ? " gauge-unknown" : "")}>
      {value != null && <div style={{ width: Math.max(0, Math.min(100, value)) + "%" }}/>}
    </div></div>;
}
export function Unknown({ children = "UNKNOWN" }: { children?: ReactNode }) {
  return <span className="unknown-state"><span aria-hidden="true">?</span> {children}</span>;
}
export function Source({ name, view }: { name: string; view: LiveGroupView }) {
  const label=groupLabel(view),received=groupReceivedTime(view);
  return <div className="system-source"><span>{name}</span>
    <strong className={label==="LIVE · OS"?"source-live":"source-stale"}>
      {label}{received && " · oldest receipt " + received.slice(11,19) + " UTC"}
    </strong></div>;
}
