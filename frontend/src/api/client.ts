/**
 * Thin fetch wrapper for the local Control Center API.
 * Every state-changing request carries X-Factory-Request (server-side CSRF guard).
 * No credentials or secrets ever live in the frontend.
 */

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
    /** Stable error code from routes that answer ``{code, message}`` (e.g. discovery). */
    public readonly code: string | null = null,
    public readonly detail: Record<string, unknown> | null = null,
  ) {
    super(message);
    this.name = "ApiError";
  }

  get offline(): boolean {
    return this.status === 0 || this.status === 502 || this.status === 503 || this.status === 504;
  }
}

type Method = "GET" | "POST" | "PUT" | "DELETE";
type RequestOptions = { idempotencyKey?: string; signal?: AbortSignal; raw?: Blob };

function detailText(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object" && !Array.isArray(detail)) {
    const message = (detail as { message?: unknown }).message;
    if (typeof message === "string") return message;
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as { loc?: unknown[]; msg?: string };
    const where = Array.isArray(first.loc) ? first.loc.filter((p) => p !== "body").join(".") : "";
    return where ? `${where}: ${first.msg ?? "invalid"}` : (first.msg ?? "Invalid request");
  }
  return "Request failed";
}

async function request(path: string, method: Method, body: unknown, options: RequestOptions, accept: string): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers: {
        Accept: accept,
        ...(options.idempotencyKey ? { "Idempotency-Key": options.idempotencyKey } : {}),
        ...(method !== "GET" ? { "X-Factory-Request": "1" } : {}),
        ...(options.raw ? { "Content-Type": "application/octet-stream" } : body !== undefined ? { "Content-Type": "application/json" } : {}),
      },
      body: options.raw ?? (body !== undefined ? JSON.stringify(body) : undefined),
      signal: options.signal,
    });
  } catch (error) {
    if (options.signal?.aborted) throw error;
    throw new ApiError(0, "The factory API is not reachable. Is `factory serve` running?");
  }
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    let code: string | null = null;
    let detail: Record<string, unknown> | null = null;
    try {
      const data = (await response.json()) as { detail?: unknown };
      if (data.detail !== undefined) message = detailText(data.detail);
      if (data.detail && typeof data.detail === "object" && !Array.isArray(data.detail)) {
        detail = data.detail as Record<string, unknown>;
        if (typeof detail.code === "string") code = detail.code;
      }
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(response.status, message, code, detail);
  }
  return response;
}

export async function api<T>(path: string, method: Method = "GET", body?: unknown, options: RequestOptions = {}): Promise<T> {
  const response = await request(path, method, body, options, "application/json");
  return (await response.json()) as T;
}

export async function postWav(path: string, body: unknown, signal: AbortSignal): Promise<Blob> {
  const response = await request(path, "POST", body, { signal }, "audio/wav");
  return response.blob();
}

export async function downloadSrt(path: string, filename: string): Promise<void> {
  const response = await request(path, "GET", undefined, {}, "application/x-subrip");
  saveAttachment(await response.blob(), filename);
}

export async function downloadEditSource(path: string, filename: string, signal: AbortSignal): Promise<void> {
  const response = await request(path, "GET", undefined, {signal}, "application/zip");
  if (response.headers.get("content-type")?.split(";")[0] !== "application/zip") {
    throw new ApiError(response.status, "Expected a ZIP attachment.");
  }
  const bytes = await response.blob();
  signal.throwIfAborted();
  saveAttachment(bytes, filename);
}

function saveAttachment(bytes: Blob, filename: string): void {
  const url = URL.createObjectURL(bytes);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "Something went wrong";
}
