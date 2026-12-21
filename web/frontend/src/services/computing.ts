type Counter = { total: number; idle: number };
type Memory = { total_bytes: number | null; available_bytes: number | null; swap_total_bytes: number | null; swap_free_bytes: number | null };
type Storage = { total_bytes: number; free_bytes: number; used_bytes: number };

export type ComputingSnapshot = {
  source: "LIVE_OS_DEVELOPMENT";
  sample_time: string;
  model: string | null;
  uptime_seconds: number | null;
  cpu_times: Record<string, Counter>;
  load_average: number[] | null;
  temperature_c: number | null;
  fan_rpm: number | null;
  memory: Memory;
  system_storage: Storage | null;
};

export async function readComputing(signal: AbortSignal): Promise<ComputingSnapshot> {
  const response = await fetch("/api/v1/development/computing", { signal, cache: "no-store" });
  if (!response.ok) throw new Error("Computing source unavailable");
  const data = await response.json() as ComputingSnapshot;
  if (data.source !== "LIVE_OS_DEVELOPMENT" || !data.cpu_times || !data.memory ||
      typeof data.sample_time !== "string") throw new Error("Unexpected computing data");
  return data;
}

export function cpuPercent(before?: Counter, after?: Counter): number | null {
  if (!before || !after) return null;
  const total = after.total - before.total;
  const idle = after.idle - before.idle;
  if (!Number.isFinite(total) || total <= 0 || !Number.isFinite(idle) || idle < 0 || idle > total) return null;
  return 100 * (total - idle) / total;
}
