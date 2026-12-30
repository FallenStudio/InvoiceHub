// Typed fetch wrapper for the same-origin /api/v1 contract. The backend reports
// failures as {detail} (HTTPException) or {ok:false, message}; both surface as ApiError
// so views can show one diagnosable message instead of a silent empty state. Structured
// errors ({error: {code}}, e.g. the company registry) also carry their code, so a view can
// react to COMPANY_REVISION_CONFLICT by reloading instead of only showing the text.
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code = "",
    // Structured per-item reasons ({error: {details}}), e.g. vouchers that cannot be approved.
    readonly details: unknown[] = [],
    // Structured FastAPI HTTPException detail dictionary ({code, message, ...extra}).
    readonly data: Record<string, unknown> | null = null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  headers?: Record<string, string>;
  timeoutMs?: number;
  signal?: AbortSignal;
  // Return a 2xx body even when it says ok:false, for endpoints whose partial failure
  // carries per-item results (subfolder creation) that the view must show.
  acceptPartial?: boolean;
}

const DEFAULT_TIMEOUT_MS = 15_000;

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), options.timeoutMs ?? DEFAULT_TIMEOUT_MS);
  options.signal?.addEventListener("abort", () => controller.abort(), { once: true });
  try {
    const mergedHeaders = options.body === undefined
      ? (options.headers && Object.keys(options.headers).length ? options.headers : undefined)
      : { "Content-Type": "application/json", ...options.headers };
    const response = await fetch(path, {
      method: options.method ?? "GET",
      headers: mergedHeaders,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: controller.signal,
      credentials: "same-origin",
    });
    const payload: unknown = await response.json().catch(() => null);
    if (!response.ok) {
      throw new ApiError(errorMessage(payload) ?? `请求失败（HTTP ${response.status}）`, response.status, errorCode(payload), errorDetails(payload), errorData(payload));
    }
    if (isRecord(payload) && payload.ok === false && !options.acceptPartial) {
      throw new ApiError(errorMessage(payload) ?? "请求未完成", response.status, errorCode(payload), errorDetails(payload), errorData(payload));
    }
    return payload as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (controller.signal.aborted) throw new ApiError("请求超时或已取消", 0);
    throw new ApiError("无法连接本机服务", 0);
  } finally {
    clearTimeout(timer);
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function errorMessage(payload: unknown): string | undefined {
  if (!isRecord(payload)) return undefined;
  for (const key of ["detail", "message"]) {
    const value = payload[key];
    if (typeof value === "string" && value.trim()) return value;
  }
  if (isRecord(payload.detail) && typeof payload.detail.message === "string") return payload.detail.message;
  return undefined;
}

function errorCode(payload: unknown): string {
  if (!isRecord(payload)) return "";
  const error = isRecord(payload.error) ? payload.error : payload.detail;
  return isRecord(error) && typeof error.code === "string" ? error.code : "";
}

function errorDetails(payload: unknown): unknown[] {
  return isRecord(payload) && isRecord(payload.error) && Array.isArray(payload.error.details) ? payload.error.details : [];
}

function errorData(payload: unknown): Record<string, unknown> | null {
  if (!isRecord(payload)) return null;
  if (isRecord(payload.detail)) return payload.detail;
  if (isRecord(payload.error)) return payload.error;
  return null;
}
