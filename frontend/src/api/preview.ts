import { request } from "./client";
import type { PreviewRef } from "./types";

export interface PreviewJob {
  job_id: string; keep_alive_url: string; idle_timeout_seconds: number; initial_page?: number;
  files: { file_number: number; name: string; preview_type: string; page_count: number;
    reason: string; page_url_template: string; text_url: string }[];
}

// Receipt, bank statement, and local company-directory capabilities have separate, company-bound
// APIs; never fall through unknown preview kinds into the active-invoice selector.
export function createPreviewJob<T = PreviewJob>(preview: PreviewRef, signal?: AbortSignal): Promise<T> {
  if ("kind" in preview) {
    if (preview.kind === "receipt") {
      return request<T>(`/api/v1/companies/${encodeURIComponent(preview.company_id)}/receipt-preview-jobs`, {
        method: "POST",
        body: preview,
        timeoutMs: 60_000,
        signal,
      });
    }
    if (preview.kind === "bank_statement") {
      return request<T>(`/api/v1/companies/${encodeURIComponent(preview.company_id)}/bank/statement-preview-jobs`, {
        method: "POST",
        body: preview,
        timeoutMs: 60_000,
        signal,
      });
    }
    if (preview.kind === "directory") {
      return request<T>(
        `/api/v1/companies/${encodeURIComponent(preview.company_id)}/directories/${encodeURIComponent(preview.dir_key)}/preview-jobs`,
        {
          method: "POST",
          body: { target_id: preview.target_id, items: preview.items },
          timeoutMs: 60_000,
          signal,
        },
      );
    }
    return Promise.reject(new Error(`不支持的预览引用类型：${String((preview as { kind?: unknown }).kind)}`));
  }
  return request<T>("/api/v1/invoices/preview-jobs", { method: "POST", body: preview, timeoutMs: 60_000, signal });
}
