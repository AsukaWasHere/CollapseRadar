import type {
  HealthResponse,
  QuarantineRequest,
  QuarantineResponse,
  ScanResponse,
  SimulateRequest,
} from "@/lib/types";

export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_COLLAPSERADAR_API || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

async function parseJsonOrThrow<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const errBody = (await res.json()) as { detail?: string };
      if (errBody?.detail) detail = errBody.detail;
    } catch {
      // Ignore non-JSON error body
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export async function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  const res = await fetch(`${API_BASE_URL}/api/health`, {
    method: "GET",
    cache: "no-store",
    signal,
  });
  return parseJsonOrThrow<HealthResponse>(res);
}

export async function getDemo(signal?: AbortSignal): Promise<ScanResponse> {
  const res = await fetch(`${API_BASE_URL}/api/demo`, {
    method: "GET",
    cache: "no-store",
    signal,
  });
  return parseJsonOrThrow<ScanResponse>(res);
}

export async function scanFiles(
  files: File[],
  options?: { textColumn?: string; categoryColumn?: string; signal?: AbortSignal },
): Promise<ScanResponse> {
  const form = new FormData();
  for (const file of files) {
    form.append("files", file);
  }
  if (options?.textColumn) {
    form.append("text_column", options.textColumn);
  }
  if (options?.categoryColumn) {
    form.append("category_column", options.categoryColumn);
  }
  const res = await fetch(`${API_BASE_URL}/api/scan`, {
    method: "POST",
    body: form,
    signal: options?.signal,
  });
  return parseJsonOrThrow<ScanResponse>(res);
}

export async function simulateRot(
  payload: SimulateRequest,
  signal?: AbortSignal,
): Promise<ScanResponse> {
  const res = await fetch(`${API_BASE_URL}/api/simulate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
  return parseJsonOrThrow<ScanResponse>(res);
}

export async function runQuarantine(
  payload: QuarantineRequest,
  signal?: AbortSignal,
): Promise<QuarantineResponse> {
  const res = await fetch(`${API_BASE_URL}/api/quarantine`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
  return parseJsonOrThrow<QuarantineResponse>(res);
}

export function getQuarantineDownloadUrl(sessionId: string): string {
  return `${API_BASE_URL}/api/quarantine/${encodeURIComponent(sessionId)}/download`;
}
