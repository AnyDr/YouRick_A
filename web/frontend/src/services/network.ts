export type NetworkSnapshot = {
  source: "LIVE_OS_DEVELOPMENT_NETWORK";
  sample_time: string;
  interfaces: { name: string; state: string | null; ipv4: string | null; wireless: boolean }[];
  http_ms: number;
};

export async function readNetwork(signal: AbortSignal): Promise<NetworkSnapshot> {
  const started = performance.now();
  const response = await fetch("/api/v1/development/network", { signal, cache: "no-store" });
  if (!response.ok) throw new Error("Network source unavailable");
  const data = await response.json() as NetworkSnapshot;
  if (data.source !== "LIVE_OS_DEVELOPMENT_NETWORK" || !Array.isArray(data.interfaces) ||
      typeof data.sample_time !== "string") throw new Error("Unexpected network data");
  return { ...data, http_ms: performance.now() - started };
}
