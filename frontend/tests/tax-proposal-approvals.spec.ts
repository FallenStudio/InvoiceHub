import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import TaxProposalApprovals from "../src/components/TaxProposalApprovals.vue";

const task = {
  task_id: "a".repeat(32),
  task_type: "agent_tax_proposal",
  status: "pending_approval",
  detail: {
    tool: "invoicehub.propose_tax_note",
    proposal: { title: "合成公开解读", content_md: "第一条：仅供测试。<script>不应执行</script>" },
  },
};

function json(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), { status, headers: { "Content-Type": "application/json" } });
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Tax MCP proposal approvals", () => {
  it("previews proposal as text and submits one explicit approval", async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (String(url) === "/api/v1/agents/approvals" && (init?.method ?? "GET") === "GET") return json([task]);
      if (String(url).endsWith("/resolve")) return json({ status: "saved" });
      return json([]);
    });
    vi.stubGlobal("fetch", fetchMock);
    const wrapper = mount(TaxProposalApprovals);
    await flushPromises();

    expect(wrapper.text()).toContain("批准前不会写入");
    expect(wrapper.text()).toContain("合成公开解读");
    expect(wrapper.find("script").exists()).toBe(false);
    await wrapper.get("button.primary").trigger("click");
    await flushPromises();
    const approvalCall = fetchMock.mock.calls.find((call) => String(call[0]).endsWith("/resolve"));
    expect(approvalCall?.[1]?.body).toBe(JSON.stringify({ choice: "approve" }));
    expect(wrapper.text()).toContain("已批准");
    wrapper.unmount();
  });

  it("checks the same task after an unknown response and never resends the approval", async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (String(url) === "/api/v1/agents/approvals" && (init?.method ?? "GET") === "GET") return json([task]);
      if (String(url).endsWith("/resolve")) return json({ detail: { code: "SERVICE_UNAVAILABLE", message: "连接中断" } }, 503);
      if (String(url).includes(task.task_id)) return json({ ...task, status: "approval_interrupted" });
      return json([]);
    });
    vi.stubGlobal("fetch", fetchMock);
    const wrapper = mount(TaxProposalApprovals);
    await flushPromises();
    await wrapper.get("button.primary").trigger("click");
    await flushPromises();

    expect(fetchMock.mock.calls.filter((call) => String(call[0]).endsWith("/resolve"))).toHaveLength(1);
    expect(fetchMock.mock.calls.some((call) => String(call[0]).includes(task.task_id))).toBe(true);
    expect(wrapper.text()).toContain("审批已中断");
    wrapper.unmount();
  });
});
