import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { nextTick } from "vue";
import { mount } from "@vue/test-utils";
import StickyHorizontalScrollbars from "../src/components/StickyHorizontalScrollbars.vue";
import {
  BAR_HEIGHT,
  DRAWER_GAP,
  MIN_THUMB_WIDTH,
  OBSTACLE_GAP,
  computeDockedScrollbars,
  computeThumbMetrics,
  scrollLeftFromThumbOffset,
} from "../src/stickyHScroll";

function setRect(el: HTMLElement, rect: { left: number; top: number; width: number; height: number }): void {
  const right = rect.left + rect.width;
  const bottom = rect.top + rect.height;
  Object.defineProperty(el, "getBoundingClientRect", {
    configurable: true,
    value: () => ({
      left: rect.left,
      top: rect.top,
      right,
      bottom,
      width: rect.width,
      height: rect.height,
      x: rect.left,
      y: rect.top,
      toJSON: () => ({}),
    }),
  });
}

function setScrollMetrics(el: HTMLElement, metrics: { clientWidth: number; scrollWidth: number; clientHeight?: number; scrollHeight?: number; scrollLeft?: number }): void {
  Object.defineProperty(el, "clientWidth", { configurable: true, value: metrics.clientWidth });
  Object.defineProperty(el, "scrollWidth", { configurable: true, value: metrics.scrollWidth });
  if (metrics.clientHeight !== undefined) {
    Object.defineProperty(el, "clientHeight", { configurable: true, value: metrics.clientHeight });
  }
  if (metrics.scrollHeight !== undefined) {
    Object.defineProperty(el, "scrollHeight", { configurable: true, value: metrics.scrollHeight });
  }
  if (metrics.scrollLeft !== undefined) {
    el.scrollLeft = metrics.scrollLeft;
  }
}

function makeWideWrap(
  parent: HTMLElement,
  opts: {
    className?: string;
    overflowX?: string;
    rect: { left: number; top: number; width: number; height: number };
    clientWidth: number;
    scrollWidth: number;
    scrollLeft?: number;
    ariaLabel?: string;
  },
): HTMLElement {
  const wrap = document.createElement("div");
  wrap.className = opts.className ?? "directory-invoices-wrap";
  wrap.style.overflowX = opts.overflowX ?? "auto";
  const table = document.createElement("table");
  table.className = "grid";
  if (opts.ariaLabel) table.setAttribute("aria-label", opts.ariaLabel);
  wrap.appendChild(table);
  parent.appendChild(wrap);
  setRect(wrap, opts.rect);
  setScrollMetrics(wrap, {
    clientWidth: opts.clientWidth,
    scrollWidth: opts.scrollWidth,
    clientHeight: opts.rect.height,
    scrollLeft: opts.scrollLeft ?? 0,
  });
  wrap.scrollTo = ((arg1?: ScrollToOptions | number) => {
    if (typeof arg1 === "object" && arg1 && typeof arg1.left === "number") {
      wrap.scrollLeft = arg1.left;
    } else if (typeof arg1 === "number") {
      wrap.scrollLeft = arg1;
    }
  }) as typeof wrap.scrollTo;
  return wrap;
}

describe("sticky horizontal scrollbar geometry", () => {
  let host: HTMLElement;

  beforeEach(() => {
    Object.defineProperty(window, "innerWidth", { configurable: true, value: 1280 });
    Object.defineProperty(window, "innerHeight", { configurable: true, value: 800 });
    host = document.createElement("div");
    host.className = "ws-content";
    host.style.overflow = "auto";
    document.body.appendChild(host);
    setRect(host, { left: 364, top: 50, width: 916, height: 750 });
    setScrollMetrics(host, { clientWidth: 900, scrollWidth: 900, clientHeight: 750, scrollHeight: 3000 });
  });

  afterEach(() => {
    document.body.innerHTML = "";
    vi.restoreAllMocks();
  });

  it("computes proportional thumb metrics with minimum width clamp", () => {
    const normal = computeThumbMetrics(800, 800, 1600, 400);
    expect(normal.thumbWidth).toBe(400);
    expect(normal.travel).toBe(400);
    expect(normal.thumbLeft).toBe(200);
    expect(normal.percent).toBe(50);

    const tiny = computeThumbMetrics(400, 200, 20000, 19800);
    expect(tiny.thumbWidth).toBe(MIN_THUMB_WIDTH);
    expect(tiny.thumbLeft).toBe(400 - MIN_THUMB_WIDTH);
    expect(tiny.percent).toBe(100);

    expect(scrollLeftFromThumbOffset(200, 400, 800)).toBe(400);
  });

  it("docks while list bottom is below viewport and hides once list bottom enters view", () => {
    const wrap = makeWideWrap(host, {
      rect: { left: 388, top: 180, width: 850, height: 1800 },
      clientWidth: 850,
      scrollWidth: 1650,
      ariaLabel: "目录发票列表",
    });

    const docked = computeDockedScrollbars([wrap], document, window);
    expect(docked).toHaveLength(1);
    expect(docked[0]!.left).toBe(388);
    expect(docked[0]!.width).toBe(850);
    expect(docked[0]!.top).toBe(800 - BAR_HEIGHT);
    expect(docked[0]!.label).toBe("目录发票列表 横向滚动条");

    // Simulate scrolling down until the bottom of the table arrives in the viewport.
    setRect(wrap, { left: 388, top: -1000, width: 850, height: 1800 });
    expect(computeDockedScrollbars([wrap], document, window)).toHaveLength(0);
  });

  it("does not dock when table does not overflow horizontally or is opted out", () => {
    const fits = makeWideWrap(host, {
      rect: { left: 388, top: 180, width: 850, height: 1800 },
      clientWidth: 850,
      scrollWidth: 850,
    });
    expect(computeDockedScrollbars([fits], document, window)).toHaveLength(0);

    const optedOut = makeWideWrap(host, {
      rect: { left: 388, top: 180, width: 850, height: 1800 },
      clientWidth: 850,
      scrollWidth: 1600,
    });
    optedOut.dataset.stickyHscroll = "off";
    expect(computeDockedScrollbars([optedOut], document, window)).toHaveLength(0);
  });

  it("stacks cleanly above visible selection bars and hides once table bottom passes above it", () => {
    const wrap = makeWideWrap(host, {
      rect: { left: 388, top: 160, width: 850, height: 1800 },
      clientWidth: 850,
      scrollWidth: 1650,
    });
    const bar = document.createElement("div");
    bar.className = "selection-bar";
    host.appendChild(bar);
    setRect(bar, { left: 388, top: 734, width: 850, height: 52 });

    const docked = computeDockedScrollbars([wrap], document, window);
    expect(docked).toHaveLength(1);
    expect(docked[0]!.top).toBe(734 - OBSTACLE_GAP - BAR_HEIGHT);

    // Once the table ends above the selection bar, the docked scrollbar hides cleanly.
    setRect(wrap, { left: 388, top: -1080, width: 850, height: 1800 });
    expect(computeDockedScrollbars([wrap], document, window)).toHaveLength(0);
  });

  it("clips width to avoid overlapping open right-side drawers", () => {
    const wrap = makeWideWrap(host, {
      rect: { left: 388, top: 160, width: 850, height: 1800 },
      clientWidth: 850,
      scrollWidth: 1650,
    });
    const drawer = document.createElement("aside");
    drawer.className = "source-preview";
    document.body.appendChild(drawer);
    setRect(drawer, { left: 760, top: 0, width: 520, height: 800 });

    const docked = computeDockedScrollbars([wrap], document, window);
    expect(docked).toHaveLength(1);
    expect(docked[0]!.left).toBe(388);
    expect(docked[0]!.width).toBe(760 - DRAWER_GAP - 388);
  });

  it("isolates open modals so background tables hide and wide tables inside modal dock at modal layer", () => {
    const bgWrap = makeWideWrap(host, {
      rect: { left: 388, top: 160, width: 850, height: 1800 },
      clientWidth: 850,
      scrollWidth: 1650,
    });
    const backdrop = document.createElement("div");
    backdrop.className = "ws-modal-back";
    setRect(backdrop, { left: 0, top: 0, width: 1280, height: 800 });
    const modal = document.createElement("div");
    modal.className = "ws-modal";
    setRect(modal, { left: 90, top: 60, width: 1100, height: 680 });
    const body = document.createElement("div");
    body.className = "ws-modal__body";
    body.style.overflow = "auto";
    setRect(body, { left: 90, top: 120, width: 1100, height: 600 });
    setScrollMetrics(body, { clientWidth: 1084, scrollWidth: 1084, clientHeight: 600, scrollHeight: 1500 });
    modal.appendChild(body);
    backdrop.appendChild(modal);
    document.body.appendChild(backdrop);

    const modalWrap = makeWideWrap(body, {
      className: "temporary-table-scroll",
      rect: { left: 108, top: 180, width: 1040, height: 1200 },
      clientWidth: 1040,
      scrollWidth: 1900,
    });

    const docked = computeDockedScrollbars([bgWrap, modalWrap], document, window);
    expect(docked).toHaveLength(1);
    expect(docked[0]!.target).toBe(modalWrap);
    expect(docked[0]!.inModal).toBe(true);
    expect(docked[0]!.top).toBe(720 - BAR_HEIGHT);
  });

  it("supports side-by-side wide tables independently", () => {
    const leftTable = makeWideWrap(host, {
      className: "overview-table-wrap",
      rect: { left: 388, top: 160, width: 410, height: 1200 },
      clientWidth: 410,
      scrollWidth: 900,
    });
    const rightTable = makeWideWrap(host, {
      className: "overview-table-wrap",
      rect: { left: 814, top: 160, width: 410, height: 1500 },
      clientWidth: 410,
      scrollWidth: 960,
    });

    const both = computeDockedScrollbars([leftTable, rightTable], document, window);
    expect(both).toHaveLength(2);
    expect(both.map((item) => item.left)).toEqual([388, 814]);

    // Left table reaches bottom while right table still extends below viewport.
    setRect(leftTable, { left: 388, top: -420, width: 410, height: 1200 });
    const rightOnly = computeDockedScrollbars([leftTable, rightTable], document, window);
    expect(rightOnly).toHaveLength(1);
    expect(rightOnly[0]!.target).toBe(rightTable);
  });
});

describe("StickyHorizontalScrollbars component", () => {
  let host: HTMLElement;
  let rafStub: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    Object.defineProperty(window, "innerWidth", { configurable: true, value: 1280 });
    Object.defineProperty(window, "innerHeight", { configurable: true, value: 800 });
    rafStub = vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb: FrameRequestCallback) => {
      cb(0);
      return 1;
    });
    vi.spyOn(window, "cancelAnimationFrame").mockImplementation(() => undefined);

    host = document.createElement("div");
    host.className = "ws-content";
    host.style.overflow = "auto";
    document.body.appendChild(host);
    setRect(host, { left: 364, top: 50, width: 916, height: 750 });
    setScrollMetrics(host, { clientWidth: 900, scrollWidth: 900, clientHeight: 750, scrollHeight: 3000 });
  });

  afterEach(() => {
    document.body.innerHTML = "";
    rafStub.mockRestore();
    vi.restoreAllMocks();
  });

  it("syncs bidirectionally with target table via step buttons, wheel, keyboard, and native scroll", async () => {
    const wrap = makeWideWrap(host, {
      rect: { left: 388, top: 160, width: 850, height: 1800 },
      clientWidth: 850,
      scrollWidth: 1850,
    });

    const wrapper = mount(StickyHorizontalScrollbars, { attachTo: document.body });
    await nextTick();

    const bar = document.body.querySelector<HTMLElement>(".ws-sticky-hscroll");
    expect(bar).not.toBeNull();
    expect(bar?.getAttribute("role")).toBe("scrollbar");
    expect(bar?.getAttribute("aria-valuenow")).toBe("0");

    const [prevBtn, nextBtn] = Array.from(bar!.querySelectorAll<HTMLButtonElement>(".ws-sticky-hscroll__step"));
    expect(prevBtn!.disabled).toBe(true);
    expect(nextBtn!.disabled).toBe(false);

    // Step right updates target.scrollLeft and ARIA progress.
    nextBtn!.click();
    await nextTick();
    expect(wrap.scrollLeft).toBeGreaterThan(0);
    expect(Number(bar!.getAttribute("aria-valuenow"))).toBeGreaterThan(0);

    // Keyboard End jumps straight to maxScroll; Home returns to 0.
    bar!.dispatchEvent(new KeyboardEvent("keydown", { key: "End", bubbles: true, cancelable: true }));
    await nextTick();
    expect(wrap.scrollLeft).toBe(1000);
    expect(bar!.getAttribute("aria-valuenow")).toBe("100");
    expect(nextBtn!.disabled).toBe(true);

    bar!.dispatchEvent(new KeyboardEvent("keydown", { key: "Home", bubbles: true, cancelable: true }));
    await nextTick();
    expect(wrap.scrollLeft).toBe(0);

    // Normal vertical wheel is NOT hijacked (defaultPrevented stays false).
    const verticalWheel = new WheelEvent("wheel", { deltaY: 120, deltaX: 0, bubbles: true, cancelable: true });
    bar!.dispatchEvent(verticalWheel);
    expect(verticalWheel.defaultPrevented).toBe(false);
    expect(wrap.scrollLeft).toBe(0);

    // Horizontal wheel / Shift+wheel scrolls target horizontally.
    const horizontalWheel = new WheelEvent("wheel", { deltaX: 150, deltaY: 0, bubbles: true, cancelable: true });
    bar!.dispatchEvent(horizontalWheel);
    await nextTick();
    expect(horizontalWheel.defaultPrevented).toBe(true);
    expect(wrap.scrollLeft).toBe(150);

    // Native horizontal scroll on target updates the docked bar thumb and aria-valuenow.
    wrap.scrollLeft = 500;
    wrap.dispatchEvent(new Event("scroll"));
    await nextTick();
    expect(bar!.getAttribute("aria-valuenow")).toBe("50");

    // Reaching the bottom of the list removes the docked bar from the DOM.
    setRect(wrap, { left: 388, top: -1020, width: 850, height: 1800 });
    host.dispatchEvent(new Event("scroll"));
    await nextTick();
    expect(document.body.querySelector(".ws-sticky-hscroll")).toBeNull();

    wrapper.unmount();
  });
});
