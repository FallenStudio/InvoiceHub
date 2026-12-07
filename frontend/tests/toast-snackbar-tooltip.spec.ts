import { flushPromises, mount } from "@vue/test-utils";
import { defineComponent } from "vue";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  pauseSnackbarTimer,
  resumeSnackbarTimer,
  showUndoSnackbar,
  snackbarState,
  triggerSnackbarUndo,
  dismissSnackbar,
} from "../src/snackbar";
import { formatNotificationBadge } from "../src/stores/notifications";
import { toast, toastMessage } from "../src/toast";
import { TOOLTIP_DELAY_MS, hideActiveTooltip, vTooltip } from "../src/tooltip";

describe("2s top toast, bottom undo snackbar, 300ms hover tooltip, and badge formatting", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    dismissSnackbar();
    hideActiveTooltip();
    toastMessage.value = null;
    document.body.innerHTML = "";
    vi.clearAllTimers();
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("defaults toast duration to 2000ms", async () => {
    toast("后台已完成增量同步");
    expect(toastMessage.value?.text).toBe("后台已完成增量同步");

    await vi.advanceTimersByTimeAsync(1999);
    expect(toastMessage.value?.text).toBe("后台已完成增量同步");

    await vi.advanceTimersByTimeAsync(1);
    expect(toastMessage.value).toBeNull();
  });

  it("shows bottom undo snackbar and invokes undo callback cleanly", async () => {
    const undo = vi.fn(async () => {});
    showUndoSnackbar("已删除 1 条规则", undo);
    expect(snackbarState.value?.text).toBe("已删除 1 条规则");
    expect(snackbarState.value?.undoLabel).toBe("撤销");
    expect(snackbarState.value?.canUndo).toBe(true);

    pauseSnackbarTimer();
    await vi.advanceTimersByTimeAsync(10_000);
    expect(snackbarState.value).not.toBeNull();
    resumeSnackbarTimer();

    await triggerSnackbarUndo();
    expect(undo).toHaveBeenCalledTimes(1);
    expect(snackbarState.value).toBeNull();
    expect(toastMessage.value?.text).toBe("已撤销");
  });

  it("auto-dismisses undo snackbar after 7000ms when not paused", async () => {
    showUndoSnackbar("已移入系统回收站 2 个文件", vi.fn());
    expect(snackbarState.value).not.toBeNull();
    await vi.advanceTimersByTimeAsync(7000);
    expect(snackbarState.value).toBeNull();
  });

  it("waits 300ms before showing v-tooltip and hides immediately on mouseleave", async () => {
    const Host = defineComponent({
      directives: { tooltip: vTooltip },
      template: `<button type="button" title="原始标题" v-tooltip="'快捷操作说明'">图标按钮</button>`,
    });
    const wrapper = mount(Host, { attachTo: document.body });
    const btn = wrapper.get("button");

    expect(btn.attributes("title")).toBeUndefined();
    expect(btn.attributes("data-tooltip")).toBe("快捷操作说明");

    await btn.trigger("mouseenter");
    await vi.advanceTimersByTimeAsync(TOOLTIP_DELAY_MS - 1);
    const tipBefore = document.body.querySelector<HTMLElement>(".ws-tooltip");
    expect(tipBefore === null || tipBefore.style.display === "none").toBe(true);

    await vi.advanceTimersByTimeAsync(1);
    const tipShown = document.body.querySelector<HTMLElement>(".ws-tooltip");
    expect(tipShown).not.toBeNull();
    expect(tipShown?.style.display).toBe("block");
    expect(tipShown?.textContent).toBe("快捷操作说明");

    await btn.trigger("mouseleave");
    expect(tipShown?.style.display).toBe("none");

    // Verify immediate cancellation before 300ms expires.
    await btn.trigger("mouseenter");
    await vi.advanceTimersByTimeAsync(150);
    await btn.trigger("mouseleave");
    await vi.advanceTimersByTimeAsync(200);
    expect(tipShown?.style.display).toBe("none");

    wrapper.unmount();
    await flushPromises();
  });

  it("formats unread notification badge with 0 hidden, 1..99 numeric, and 99+ above 99", () => {
    expect(formatNotificationBadge(0)).toBe("");
    expect(formatNotificationBadge(-3)).toBe("");
    expect(formatNotificationBadge(1)).toBe("1");
    expect(formatNotificationBadge(99)).toBe("99");
    expect(formatNotificationBadge(100)).toBe("99+");
    expect(formatNotificationBadge(256)).toBe("99+");
  });
});
