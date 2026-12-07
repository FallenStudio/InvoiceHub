import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import InvoicePreviewZoomStage from "../src/components/InvoicePreviewZoomStage.vue";
import ServerPreviewDrawer from "../src/components/ServerPreviewDrawer.vue";
import SourcePreview from "../src/components/SourcePreview.vue";

function jsonResponse(payload: unknown): Response {
  return new Response(JSON.stringify(payload), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

describe("invoice preview backdrop, highlighted close button, and centered zoom", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    document.documentElement.classList.remove("ws-modal-open");
  });

  it("renders left translucent backdrop, highlighted close button, and dismisses on backdrop click in SourcePreview", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url === "/api/v1/invoices/preview-jobs") {
          return jsonResponse({
            job_id: "pj_1",
            keep_alive_url: "/api/v1/invoices/preview-jobs/pj_1/keep-alive",
            idle_timeout_seconds: 900,
            files: [
              {
                file_number: 1,
                name: "inv.pdf",
                preview_type: "pages",
                page_count: 2,
                reason: "",
                page_url_template: "/api/v1/invoices/preview-jobs/pj_1/files/1/pages/{page_number}",
                text_url: "",
              },
            ],
          });
        }
        return jsonResponse({ ok: true });
      }),
    );

    const wrapper = mount(SourcePreview, {
      props: {
        label: "inv.pdf",
        preview: { target_id: "t1", items: [{ invoice_key: "k1", source_path: "/watch/inv.pdf" }] },
      },
    });
    await flushPromises();

    expect(wrapper.find(".source-preview-layer").exists()).toBe(true);
    expect(wrapper.find(".source-preview__backdrop").exists()).toBe(true);
    expect(wrapper.find("button.source-preview__close").exists()).toBe(true);
    expect(wrapper.get("img.source-preview__page").attributes("src")).toContain("/pages/1");
    expect(document.documentElement.classList.contains("ws-modal-open")).toBe(true);

    await wrapper.get(".source-preview__backdrop").trigger("click");
    expect(wrapper.emitted("close")).toHaveLength(1);

    await wrapper.get("button.source-preview__close").trigger("click");
    expect(wrapper.emitted("close")).toHaveLength(2);

    wrapper.unmount();
    expect(document.documentElement.classList.contains("ws-modal-open")).toBe(false);
  });

  it("renders left backdrop and highlighted close button in ServerPreviewDrawer", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init: RequestInit = {}) => {
        if (url === "/api/v1/sources/src1/previews" && init.method === "POST") {
          return jsonResponse({
            ok: true,
            source_id: "src1",
            job_id: "sj_1",
            keep_alive_url: "/api/v1/sources/src1/previews/sj_1/keep-alive",
            idle_timeout_seconds: 900,
            files: [
              {
                file_number: 1,
                name: "srv.pdf",
                preview_type: "pages",
                page_count: 1,
                reason: "",
                stale: false,
                verified_at: "2026-12-07 10:00:00",
                page_url_template: "/api/v1/sources/src1/previews/sj_1/files/1/pages/{page_number}",
                text_url: "",
              },
            ],
          });
        }
        return jsonResponse({ ok: true });
      }),
    );

    const wrapper = mount(ServerPreviewDrawer, {
      props: { sourceId: "src1", entryIds: ["e1"], label: "srv.pdf", allowStale: false },
    });
    await flushPromises();

    expect(wrapper.find(".source-preview__backdrop").exists()).toBe(true);
    expect(wrapper.find("button.source-preview__close").exists()).toBe(true);
    await wrapper.get(".source-preview__backdrop").trigger("click");
    expect(wrapper.emitted("close")).toHaveLength(1);

    wrapper.unmount();
  });

  it("scales symmetrically and keeps zoom bounded on button clicks and wheel events in InvoicePreviewZoomStage", async () => {
    const wrapper = mount(InvoicePreviewZoomStage, {
      props: {
        src: "/page/1",
        alt: "发票第一页",
        resetKey: "1-1",
      },
    });
    const viewport = wrapper.get(".preview-zoom__viewport").element as HTMLElement;
    Object.defineProperty(viewport, "clientWidth", { configurable: true, value: 400 });
    Object.defineProperty(viewport, "clientHeight", { configurable: true, value: 500 });
    Object.defineProperty(viewport, "scrollWidth", { configurable: true, value: 800 });
    Object.defineProperty(viewport, "scrollHeight", { configurable: true, value: 1000 });

    expect(wrapper.get(".preview-zoom").attributes("data-scale")).toBe("1.00");
    expect(wrapper.get(".preview-zoom__pct").text()).toBe("100%");

    await wrapper.get('button[aria-label="放大"]').trigger("click");
    expect(wrapper.get(".preview-zoom").attributes("data-scale")).toBe("1.15");
    expect(wrapper.get(".preview-zoom__pct").text()).toBe("115%");

    const wheelUp = new WheelEvent("wheel", { deltaY: -120, bubbles: true, cancelable: true });
    viewport.dispatchEvent(wheelUp);
    await flushPromises();
    expect(wheelUp.defaultPrevented).toBe(true);
    expect(wrapper.get(".preview-zoom").attributes("data-scale")).toBe("1.30");

    // Repeated wheel up clamps at maxScale (3.00).
    for (let i = 0; i < 20; i += 1) {
      viewport.dispatchEvent(new WheelEvent("wheel", { deltaY: -120, bubbles: true, cancelable: true }));
    }
    await flushPromises();
    expect(wrapper.get(".preview-zoom").attributes("data-scale")).toBe("3.00");
    expect(wrapper.get('button[aria-label="放大"]').attributes("disabled")).toBeDefined();

    // Repeated wheel down clamps at minScale (0.50).
    for (let i = 0; i < 30; i += 1) {
      viewport.dispatchEvent(new WheelEvent("wheel", { deltaY: 120, bubbles: true, cancelable: true }));
    }
    await flushPromises();
    expect(wrapper.get(".preview-zoom").attributes("data-scale")).toBe("0.50");
    expect(wrapper.get('button[aria-label="缩小"]').attributes("disabled")).toBeDefined();

    await wrapper.get('button[aria-label="重置缩放"]').trigger("click");
    expect(wrapper.get(".preview-zoom").attributes("data-scale")).toBe("1.00");

    wrapper.unmount();
  });
});
