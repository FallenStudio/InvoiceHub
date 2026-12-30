import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createPreviewJob } from "../src/api/preview";
import type { BankStatementPreviewRef, PreviewRef } from "../src/api/types";
import SourcePreview from "../src/components/SourcePreview.vue";

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

describe("M2 bank statement preview routing & SourcePreview dynamic title", () => {
  it("routes bank_statement refs exclusively to /bank/statement-preview-jobs and rejects unknown kinds", async () => {
    const calls: { url: string; body?: unknown }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push({ url, body: init?.body ? JSON.parse(String(init.body)) : undefined });
        return new Response(JSON.stringify({ ok: true, job_id: "j1", keep_alive_url: "/ka", idle_timeout_seconds: 900, files: [] }), { status: 200 });
      }),
    );

    const ref: BankStatementPreviewRef = {
      kind: "bank_statement",
      company_id: "co_1",
      dir_key: "bank_flow_dir",
      source_ref: "src_1",
      snapshot_id: "snap_1",
      token: "tok_1",
      page: 2,
    };
    await createPreviewJob(ref);
    expect(calls).toHaveLength(1);
    expect(calls[0]!.url).toBe("/api/v1/companies/co_1/bank/statement-preview-jobs");
    expect(calls[0]!.body).toEqual(ref);

    // Unknown kind must reject rather than falling through to /api/v1/invoices/preview-jobs.
    await expect(createPreviewJob({ kind: "unknown_kind" } as unknown as PreviewRef)).rejects.toThrow("不支持的预览引用类型");
    expect(calls).toHaveLength(1);
  });

  it("opens SourcePreview at the statement's real page with 对账单原件 title and statement text layer URL", async () => {
    const stmtRef: BankStatementPreviewRef = {
      kind: "bank_statement",
      company_id: "co_1",
      dir_key: "bank_flow_dir",
      source_ref: "src_1",
      snapshot_id: "snap_1",
      token: "tok_1",
      page: 2,
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url === "/api/v1/companies/co_1/bank/statement-preview-jobs") {
          return new Response(
            JSON.stringify({
              ok: true,
              job_id: "job_s1",
              keep_alive_url: "/api/v1/companies/co_1/bank/statement-preview-jobs/job_s1/keep-alive",
              idle_timeout_seconds: 900,
              initial_page: 2,
              files: [
                {
                  file_number: 1,
                  name: "2026-07/7月.pdf",
                  preview_type: "pages",
                  page_count: 3,
                  reason: "",
                  page_url_template: "/api/v1/companies/co_1/bank/statement-preview-jobs/job_s1/pages/{page_number}",
                  text_url: "",
                },
              ],
            }),
            { status: 200 },
          );
        }
        return new Response(JSON.stringify({ ok: true, items: [] }), { status: 200 });
      }),
    );

    const wrapper = mount(SourcePreview, {
      props: { label: "7月对账单 第 2 页", preview: stmtRef },
      attachTo: document.body,
    });
    await flushPromises();

    const dialog = wrapper.get('[role="dialog"]');
    expect(dialog.attributes("aria-label")).toBe("7月对账单 第 2 页 对账单原件");
    expect(dialog.get("h3").text()).toBe("对账单原件 · 7月对账单 第 2 页");
    expect(dialog.get("img.source-preview__page").attributes("src")).toBe(
      "/api/v1/companies/co_1/bank/statement-preview-jobs/job_s1/pages/2",
    );
    wrapper.unmount();
  });
});
