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
  ) {
    super(message);
    this.name = "ApiError";
  }

  get offline(): boolean {
    return this.status === 0 || this.status === 502 || this.status === 503 || this.status === 504;
  }
}

type Method = "GET" | "POST" | "PUT" | "DELETE";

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

export async function api<T>(path: string, method: Method = "GET", body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers: {
        Accept: "application/json",
        ...(method !== "GET" ? { "X-Factory-Request": "1" } : {}),
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, "The factory API is not reachable. Is `factory serve` running?");
  }
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    let code: string | null = null;
    try {
      const data = (await response.json()) as { detail?: unknown };
      if (data.detail !== undefined) message = detailText(data.detail);
      const c = (data.detail as { code?: unknown } | undefined)?.code;
      if (typeof c === "string") code = c;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(response.status, message, code);
  }
  return (await response.json()) as T;
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "Something went wrong";
}
