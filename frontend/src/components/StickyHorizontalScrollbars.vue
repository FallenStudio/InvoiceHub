<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import {
  WORKSPACE_HSCROLL_SELECTOR,
  clamp,
  computeDockedScrollbars,
  computeThumbMetrics,
  scrollLeftFromThumbOffset,
  type DockedScrollbar,
} from "../stickyHScroll";

// Renders persistent bottom horizontal scrollbars for any wide workspace table whose real
// bottom edge is currently scrolled below the visible viewport, hiding automatically once
// the list bottom scrolls into view.
const bars = ref<DockedScrollbar[]>([]);
const draggingId = ref<string | null>(null);
const trackRefs = new Map<string, HTMLElement>();
const trackWidths = ref<Record<string, number>>({});

let candidates: HTMLElement[] = [];
let candidatesDirty = true;
let scheduled = false;
let rafId: number | null = null;
let resizeObserver: ResizeObserver | null = null;
let mutationObserver: MutationObserver | null = null;
const observedElements = new Set<Element>();

interface DragSession {
  id: string;
  target: HTMLElement;
  pointerId: number;
  captureEl: HTMLElement;
  startX: number;
  startScrollLeft: number;
  trackWidth: number;
}
let dragSession: DragSession | null = null;

function setTrackRef(id: string, el: unknown): void {
  if (el instanceof HTMLElement) {
    trackRefs.set(id, el);
    const width = el.clientWidth;
    if (width > 0 && trackWidths.value[id] !== width) {
      trackWidths.value = { ...trackWidths.value, [id]: width };
    }
  } else {
    trackRefs.delete(id);
  }
}

function syncObservedElements(list: readonly HTMLElement[]): void {
  if (!resizeObserver) return;
  const next = new Set<Element>();
  const shell = document.querySelector(".shell");
  if (shell) next.add(shell);
  const content = document.querySelector(".content");
  if (content) next.add(content);
  for (let i = 0; i < list.length; i += 1) {
    const el = list[i]!;
    next.add(el);
    // Watch the inner <table> as well so column show/hide or async row loads resize scrollWidth immediately.
    const table = el.tagName === "TABLE" ? null : el.querySelector("table");
    if (table) next.add(table);
  }
  for (const prev of observedElements) {
    if (!next.has(prev)) {
      resizeObserver.unobserve(prev);
      observedElements.delete(prev);
    }
  }
  for (const el of next) {
    if (!observedElements.has(el)) {
      resizeObserver.observe(el);
      observedElements.add(el);
    }
  }
}

function refreshCandidates(): void {
  candidates = Array.from(document.querySelectorAll<HTMLElement>(WORKSPACE_HSCROLL_SELECTOR));
  candidatesDirty = false;
  syncObservedElements(candidates);
}

function recompute(): void {
  scheduled = false;
  rafId = null;
  if (candidatesDirty) refreshCandidates();
  const next = computeDockedScrollbars(candidates, document, window);
  bars.value = next;

  // Keep cached track widths fresh after layout/width changes.
  let widthsChanged = false;
  const nextWidths: Record<string, number> = {};
  for (let i = 0; i < next.length; i += 1) {
    const item = next[i]!;
    const trackEl = trackRefs.get(item.id);
    const measured = trackEl?.clientWidth || Math.max(0, item.width - 50);
    nextWidths[item.id] = measured;
    if (trackWidths.value[item.id] !== measured) widthsChanged = true;
  }
  if (widthsChanged || Object.keys(trackWidths.value).length !== next.length) {
    trackWidths.value = nextWidths;
  }
}

function scheduleRecompute(markDirty = false): void {
  if (markDirty) candidatesDirty = true;
  if (scheduled) return;
  scheduled = true;
  const id = window.requestAnimationFrame(recompute);
  if (scheduled) rafId = id;
}

function updateScrollPositionFast(target: HTMLElement): boolean {
  const index = bars.value.findIndex((item) => item.target === target);
  if (index === -1) return false;
  const current = bars.value[index]!;
  const scrollWidth = target.scrollWidth;
  const clientWidth = target.clientWidth;
  const maxScroll = Math.max(0, scrollWidth - clientWidth);
  if (maxScroll < 2) {
    scheduleRecompute(false);
    return true;
  }
  if (
    current.scrollLeft === target.scrollLeft &&
    current.scrollWidth === scrollWidth &&
    current.clientWidth === clientWidth
  ) {
    return true;
  }
  const updated = bars.value.slice();
  updated[index] = {
    ...current,
    scrollLeft: target.scrollLeft,
    scrollWidth,
    clientWidth,
    maxScroll,
  };
  bars.value = updated;
  return true;
}

function onAnyScroll(event: Event): void {
  const target = event.target;
  if (target instanceof HTMLElement && updateScrollPositionFast(target)) {
    return;
  }
  scheduleRecompute(false);
}

function onResize(): void {
  scheduleRecompute(false);
}

function thumbFor(bar: DockedScrollbar) {
  const trackWidth = trackWidths.value[bar.id] ?? Math.max(0, bar.width - 50);
  return computeThumbMetrics(trackWidth, bar.clientWidth, bar.scrollWidth, bar.scrollLeft);
}

function applyScrollLeft(bar: DockedScrollbar, nextLeft: number, smooth = false): void {
  const maxScroll = Math.max(0, bar.target.scrollWidth - bar.target.clientWidth);
  const clamped = clamp(nextLeft, 0, maxScroll);
  const reducedMotion = typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (smooth && !reducedMotion && typeof bar.target.scrollTo === "function") {
    bar.target.scrollTo({ left: clamped, behavior: "smooth" });
  } else {
    bar.target.scrollLeft = clamped;
  }
  updateScrollPositionFast(bar.target);
}

function stepScroll(bar: DockedScrollbar, direction: -1 | 1): void {
  const step = Math.max(140, Math.round(bar.clientWidth * 0.45));
  applyScrollLeft(bar, bar.target.scrollLeft + direction * step, true);
}

function onThumbPointerDown(bar: DockedScrollbar, event: PointerEvent): void {
  if (event.button !== 0) return;
  event.preventDefault();
  event.stopPropagation();
  const trackEl = trackRefs.get(bar.id);
  const trackWidth = trackEl?.clientWidth || Math.max(0, bar.width - 50);
  const captureEl = event.currentTarget as HTMLElement;
  try {
    captureEl.setPointerCapture?.(event.pointerId);
  } catch {
    // Ignore pointer capture errors in synthetic test environments.
  }
  dragSession = {
    id: bar.id,
    target: bar.target,
    pointerId: event.pointerId,
    captureEl,
    startX: event.clientX,
    startScrollLeft: bar.target.scrollLeft,
    trackWidth,
  };
  draggingId.value = bar.id;
}

function onTrackPointerDown(bar: DockedScrollbar, event: PointerEvent): void {
  if (event.button !== 0) return;
  event.preventDefault();
  const trackEl = event.currentTarget as HTMLElement;
  const trackRect = trackEl.getBoundingClientRect();
  const trackWidth = trackRect.width || trackEl.clientWidth;
  if (trackWidth <= 0) return;

  const metrics = computeThumbMetrics(trackWidth, bar.target.clientWidth, bar.target.scrollWidth, bar.target.scrollLeft);
  const clickX = event.clientX - trackRect.left;
  const desiredThumbLeft = clamp(clickX - metrics.thumbWidth / 2, 0, metrics.travel);
  const nextLeft = scrollLeftFromThumbOffset(desiredThumbLeft, metrics.travel, Math.max(0, bar.target.scrollWidth - bar.target.clientWidth));
  applyScrollLeft(bar, nextLeft, false);

  try {
    trackEl.setPointerCapture?.(event.pointerId);
  } catch {
    // Ignore pointer capture errors in synthetic test environments.
  }
  dragSession = {
    id: bar.id,
    target: bar.target,
    pointerId: event.pointerId,
    captureEl: trackEl,
    startX: event.clientX,
    startScrollLeft: nextLeft,
    trackWidth,
  };
  draggingId.value = bar.id;
}

function onPointerMove(event: PointerEvent): void {
  if (!dragSession || event.pointerId !== dragSession.pointerId) return;
  const target = dragSession.target;
  const maxScroll = Math.max(0, target.scrollWidth - target.clientWidth);
  const metrics = computeThumbMetrics(dragSession.trackWidth, target.clientWidth, target.scrollWidth, target.scrollLeft);
  if (metrics.travel <= 0 || maxScroll <= 0) return;
  const deltaX = event.clientX - dragSession.startX;
  const nextLeft = clamp(dragSession.startScrollLeft + (deltaX / metrics.travel) * maxScroll, 0, maxScroll);
  target.scrollLeft = nextLeft;
  updateScrollPositionFast(target);
}

function endDrag(event: PointerEvent): void {
  if (!dragSession || event.pointerId !== dragSession.pointerId) return;
  try {
    dragSession.captureEl.releasePointerCapture?.(event.pointerId);
  } catch {
    // Ignore release errors when element unmounted during drag.
  }
  dragSession = null;
  draggingId.value = null;
}

function onBarWheel(bar: DockedScrollbar, event: WheelEvent): void {
  // Never hijack normal vertical scrolling; forward only horizontal gestures or Shift+wheel.
  const delta = event.deltaX !== 0 ? event.deltaX : event.shiftKey ? event.deltaY : 0;
  if (!delta) return;
  event.preventDefault();
  applyScrollLeft(bar, bar.target.scrollLeft + delta, false);
}

function onBarKeydown(bar: DockedScrollbar, event: KeyboardEvent): void {
  const step = 80;
  const page = Math.max(160, Math.round(bar.clientWidth * 0.8));
  let next: number | null = null;
  if (event.key === "ArrowLeft") next = bar.target.scrollLeft - step;
  else if (event.key === "ArrowRight") next = bar.target.scrollLeft + step;
  else if (event.key === "PageUp") next = bar.target.scrollLeft - page;
  else if (event.key === "PageDown") next = bar.target.scrollLeft + page;
  else if (event.key === "Home") next = 0;
  else if (event.key === "End") next = bar.maxScroll;
  if (next === null) return;
  event.preventDefault();
  applyScrollLeft(bar, next, false);
}

onMounted(() => {
  window.addEventListener("scroll", onAnyScroll, { capture: true, passive: true });
  window.addEventListener("resize", onResize, { passive: true });
  window.addEventListener("pointermove", onPointerMove);
  window.addEventListener("pointerup", endDrag);
  window.addEventListener("pointercancel", endDrag);

  if (typeof ResizeObserver === "function") {
    resizeObserver = new ResizeObserver(() => scheduleRecompute(false));
  }
  if (typeof MutationObserver === "function") {
    const isOwnNode = (node: Node): boolean =>
      node instanceof Element && (node.hasAttribute("data-sticky-hscroll-root") || !!node.closest("[data-sticky-hscroll-root]"));
    mutationObserver = new MutationObserver((records) => {
      let relevant = false;
      let structural = false;
      for (let i = 0; i < records.length; i += 1) {
        const record = records[i]!;
        if (isOwnNode(record.target)) continue;
        if (record.type === "childList") {
          const allOwn =
            (record.addedNodes.length > 0 || record.removedNodes.length > 0) &&
            Array.from(record.addedNodes).every(isOwnNode) &&
            Array.from(record.removedNodes).every(isOwnNode);
          if (allOwn) continue;
          relevant = true;
          structural = true;
          break;
        }
        relevant = true;
      }
      if (relevant) scheduleRecompute(structural);
    });
    mutationObserver.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["style", "class", "hidden", "open"],
    });
  }
  scheduleRecompute(true);
});

onBeforeUnmount(() => {
  if (rafId !== null) window.cancelAnimationFrame(rafId);
  scheduled = false;
  rafId = null;
  window.removeEventListener("scroll", onAnyScroll, true);
  window.removeEventListener("resize", onResize);
  window.removeEventListener("pointermove", onPointerMove);
  window.removeEventListener("pointerup", endDrag);
  window.removeEventListener("pointercancel", endDrag);
  resizeObserver?.disconnect();
  resizeObserver = null;
  observedElements.clear();
  mutationObserver?.disconnect();
  mutationObserver = null;
  dragSession = null;
  draggingId.value = null;
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="bars.length"
      class="ws-sticky-hscroll-layer"
      :class="{ 'ws-sticky-hscroll-layer--modal': bars.some((item) => item.inModal) }"
      data-sticky-hscroll-root="true"
    >
      <div
        v-for="bar in bars"
        :key="bar.id"
        class="ws-sticky-hscroll"
        :class="{ 'ws-sticky-hscroll--modal': bar.inModal, 'is-dragging': draggingId === bar.id }"
        :style="{ left: `${bar.left}px`, top: `${bar.top}px`, width: `${bar.width}px` }"
        role="scrollbar"
        aria-orientation="horizontal"
        :aria-label="bar.label"
        aria-valuemin="0"
        aria-valuemax="100"
        :aria-valuenow="thumbFor(bar).percent"
        tabindex="0"
        @wheel="onBarWheel(bar, $event)"
        @keydown="onBarKeydown(bar, $event)"
      >
        <button
          type="button"
          class="ws-sticky-hscroll__step"
          aria-label="向左滚动"
          :disabled="bar.scrollLeft <= 1"
          tabindex="-1"
          @pointerdown.stop
          @click="stepScroll(bar, -1)"
        >
          <svg viewBox="0 0 12 12" aria-hidden="true"><path d="M7.5 2.5L4 6l3.5 3.5" /></svg>
        </button>
        <div
          :ref="(el) => setTrackRef(bar.id, el)"
          class="ws-sticky-hscroll__track"
          @pointerdown="onTrackPointerDown(bar, $event)"
        >
          <div class="ws-sticky-hscroll__rail" aria-hidden="true" />
          <div
            class="ws-sticky-hscroll__thumb"
            :style="{
              width: `${thumbFor(bar).thumbWidth}px`,
              transform: `translateX(${thumbFor(bar).thumbLeft}px)`,
            }"
            @pointerdown="onThumbPointerDown(bar, $event)"
          />
        </div>
        <button
          type="button"
          class="ws-sticky-hscroll__step"
          aria-label="向右滚动"
          :disabled="bar.scrollLeft >= bar.maxScroll - 1"
          tabindex="-1"
          @pointerdown.stop
          @click="stepScroll(bar, 1)"
        >
          <svg viewBox="0 0 12 12" aria-hidden="true"><path d="M4.5 2.5L8 6l-3.5 3.5" /></svg>
        </button>
      </div>
    </div>
  </Teleport>
</template>
