export type DevelopmentStatus = { mode: "DEVELOPMENT"; status: "REACHABLE"; backend_version: string; hardware_dispatch: false };

export async function readDevelopmentStatus(signal: AbortSignal): Promise<DevelopmentStatus> {
  const response = await fetch("/api/v1/development/status", { signal, cache: "no-store" });
  if (!response.ok) throw new Error("Development backend unavailable");
  const data = await response.json() as Partial<DevelopmentStatus>;
  if (data.mode !== "DEVELOPMENT" || data.status !== "REACHABLE" ||
      data.hardware_dispatch !== false || typeof data.backend_version !== "string") {
    throw new Error("Unexpected development endpoint response");
  }
  return data as DevelopmentStatus;
}
