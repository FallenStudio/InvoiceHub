import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import HotCoffeeCup, { resetHotCupCycleForTests, triggerCupFlip } from "../src/components/HotCoffeeCup.vue";
import SettingsAboutPanel from "../src/components/SettingsAboutPanel.vue";
import SponsorModal from "../src/components/SponsorModal.vue";
import { filterSettingsGroups } from "../src/settingsRegistry";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
  resetHotCupCycleForTests();
  document.body.innerHTML = "";
});

describe("WS-18 voluntary open-source sponsor modal", () => {
  it("keeps a single styled About CTA without duplicating the top hero card, switches Alipay QR, and degrades cleanly", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);

    const panel = mount(SettingsAboutPanel, {
      props: { about: null },
      global: { plugins: [pinia], stubs: { Teleport: true } },
      attachTo: document.body,
    });
    const open = vi.fn();
    panel.element.addEventListener("open-sponsor", open);
    expect(panel.find(".settings-about-hero button").exists()).toBe(false);
    expect(panel.findAll(".sponsor-cta-btn")).toHaveLength(1);
    await panel.get(".sponsor-cta-btn").trigger("click");
    expect(open).toHaveBeenCalledOnce();
    expect(panel.findComponent(SponsorModal).exists()).toBe(false);
    panel.unmount();

    const wrapper = mount(SponsorModal, {
      props: { companionDays: 651 },
      attachTo: document.body,
      global: { stubs: { Teleport: true } },
    });
    expect(wrapper.text()).toContain("咖啡加持，InvoiceHub 动力全开！");
    expect(wrapper.text()).toContain("感谢您陪伴本地整理账前资料 651 天。");
    expect(wrapper.text()).toContain("全部功能永久免费");
    expect(wrapper.text()).toContain("不提供开票服务");
    expect(wrapper.text()).toContain("与相关品牌无任何关联");
    expect(wrapper.findAll("code")).toHaveLength(0);

    // Default tier: Manner ¥19.9.
    expect(wrapper.findAll("button.sponsor-tier")).toHaveLength(3);
    expect(wrapper.findAll("button.sponsor-tier")[1]!.attributes("aria-pressed")).toBe("true");
    expect(wrapper.findAll("img.sponsor-qr-img").map((img) => img.attributes("src"))).toEqual([
      expect.stringContaining("/static/sponsor/qr-wechat-reward.png"),
      expect.stringContaining("/static/sponsor/qr-alipay-19_9.png"),
    ]);

    const previous = wrapper.findAll("img.sponsor-qr-img")[1]!;
    await previous.trigger("load");
    await flushPromises();
    expect(wrapper.findAll("img.sponsor-qr-img")[1]!.classes()).not.toContain("sponsor-qr-img--loading");
    // Click Luckin ¥9.9 -> Alipay QR swaps while WeChat reward QR stays fixed.
    await wrapper.findAll("button.sponsor-tier")[0]!.trigger("click");
    await flushPromises();
    expect(wrapper.findAll("button.sponsor-tier")[0]!.attributes("aria-pressed")).toBe("true");
    expect(wrapper.text()).toContain("提神续命");
    expect(wrapper.findAll("img.sponsor-qr-img").map((img) => img.attributes("src"))).toEqual([
      expect.stringContaining("/static/sponsor/qr-wechat-reward.png"),
      expect.stringContaining("/static/sponsor/qr-alipay-9_9.png"),
    ]);

    const next = wrapper.findAll("img.sponsor-qr-img")[1]!;
    expect(next.element).not.toBe(previous.element);
    expect(next.classes()).toContain("sponsor-qr-img--loading");
    await previous.trigger("error");
    expect(wrapper.find(".sponsor-qr-fallback").exists()).toBe(false);
    await next.trigger("load");
    await flushPromises();
    expect(wrapper.findAll("img.sponsor-qr-img")[1]!.classes()).not.toContain("sponsor-qr-img--loading");

    // ArrowLeft wraps to Peet's ¥39.9.
    await wrapper.findAll("button.sponsor-tier")[0]!.trigger("keydown", { key: "ArrowLeft" });
    await flushPromises();
    expect(wrapper.findAll("button.sponsor-tier")[2]!.attributes("aria-pressed")).toBe("true");
    expect(wrapper.text()).toContain("满血复活");
    expect(wrapper.findAll("img.sponsor-qr-img")[1]!.attributes("src")).toContain("/static/sponsor/qr-alipay-39_9.png");

    // Missing QR image degrades gracefully instead of showing a broken image.
    await wrapper.findAll("img.sponsor-qr-img")[1]!.trigger("error");
    await flushPromises();
    expect(wrapper.text()).toContain("支付宝收钱码暂时无法显示");
    expect(wrapper.findAll("img.sponsor-qr-img")).toHaveLength(1);
    expect(wrapper.get("img.sponsor-qr-img").attributes("src")).toContain("wechat");
    await wrapper.findAll("button.sponsor-tier")[1]!.trigger("click");
    expect(wrapper.find(".sponsor-qr-fallback").exists()).toBe(false);
    expect(wrapper.findAll("img.sponsor-qr-img")[1]!.attributes("src")).toContain("19_9");

    await wrapper.findAll("button").find((b) => b.text() === "关闭")!.trigger("click");
    await flushPromises();
    expect(wrapper.emitted("close")).toHaveLength(1);
    wrapper.unmount();
  });

  it("keeps the cup still with reduced motion enabled", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("matchMedia", () => ({ matches: true }));
    const cup = mount(HotCoffeeCup);
    triggerCupFlip();
    vi.advanceTimersByTime(9000);
    await flushPromises();
    expect(cup.attributes("data-flip-stage")).toBe("idle");
    expect(cup.attributes("data-cup-variant")).toBe("crimson");
    cup.unmount();
  });

  it("hides unavailable companion days and indexes sponsor keywords in settings search", async () => {
    const modal = mount(SponsorModal, {
      props: { companionDays: 0, developerName: "测试作者" },
      global: { stubs: { Teleport: true } },
    });
    expect(modal.find(".sponsor-companion").exists()).toBe(false);
    await modal.setProps({ companionDays: undefined });
    expect(modal.find(".sponsor-companion").exists()).toBe(false);
    modal.unmount();

    const matched = filterSettingsGroups("打赏").flatMap((group) => group.items.map((item) => item.id));
    expect(matched).toContain("about");
    const coffeeMatched = filterSettingsGroups("咖啡").flatMap((group) => group.items.map((item) => item.id));
    expect(coffeeMatched).toContain("about");

    // HotCoffeeCup cycles across all 3 isotropic designer cups with a 3D flip, pauses when requested, and degrades on error.
    vi.useFakeTimers();
    const railCup = mount(HotCoffeeCup, { props: { size: "rail", cycleMs: 5000 } });
    expect(railCup.find(".hot-cup").attributes("data-cup-variant")).toBe("crimson");
    expect(railCup.find("img.hot-cup__img").attributes("src")).toContain("/static/sponsor/hot-cup-crimson.webp");
    expect(railCup.findAll(".hot-cup__steam")).toHaveLength(0);

    triggerCupFlip();
    await flushPromises();
    expect(railCup.find(".hot-cup").attributes("data-flip-stage")).toBe("out");
    vi.advanceTimersByTime(250);
    await flushPromises();
    expect(railCup.find(".hot-cup").attributes("data-cup-variant")).toBe("watercolor");
    expect(railCup.find("img.hot-cup__img").attributes("src")).toContain("/static/sponsor/hot-cup-watercolor.webp");
    vi.advanceTimersByTime(360);
    await flushPromises();
    expect(railCup.find(".hot-cup").attributes("data-flip-stage")).toBe("idle");

    // Advance via interval to obsidian cup, then verify paused state holds variant steady.
    vi.advanceTimersByTime(5600);
    await flushPromises();
    expect(railCup.find(".hot-cup").attributes("data-cup-variant")).toBe("obsidian");
    expect(railCup.find("img.hot-cup__img").attributes("src")).toContain("/static/sponsor/hot-cup-obsidian.webp");

    await railCup.setProps({ paused: true });
    vi.advanceTimersByTime(10000);
    await flushPromises();
    expect(railCup.find(".hot-cup").attributes("data-cup-variant")).toBe("obsidian");

    await railCup.find("img.hot-cup__img").trigger("error");
    await flushPromises();
    expect(railCup.find("svg.hot-cup__fallback").exists()).toBe(true);
    railCup.unmount();
  });
});
