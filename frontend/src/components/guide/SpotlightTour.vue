<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { GUIDE_MODULE_MAP } from "../../guides/guideRegistry";
import { findVisibleGuideAnchor } from "../../guides/guideContext";
import { useGuideTour } from "../../composables/useGuideTour";
import GuideDiagram from "./GuideDiagram.vue";

const guide = useGuideTour();

const rect = ref<{ top: number; left: number; width: number; height: number } | null>(null);
const cardRef = ref<HTMLElement | null>(null);
const cardPos = ref({ top: 96, left: 24 });
let resizeObserver: ResizeObserver | null = null;
let observedEl: HTMLElement | null = null;

const step = computed(() => guide.currentStep.value);
const stepCount = computed(() => guide.tourSteps.value.length);
const isFirst = computed(() => guide.tourIndex.value <= 0);
const isLast = computed(() => guide.tourIndex.value + 1 >= stepCount.value);
const activeModule = computed(() => (step.value ? GUIDE_MODULE_MAP[step.value.moduleId] : null));

const showFallbackDiagram = computed(() => Boolean(guide.tourDegradedReason.value || !rect.value));

function disconnectObserver(): void {
  if (resizeObserver && observedEl) {
    resizeObserver.unobserve(observedEl);
  }
  observedEl = null;
}

function positionCard(): void {
  if (typeof window === "undefined") return;
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const cardEl = cardRef.value;
  const cardW = cardEl ? cardEl.offsetWidth : Math.min(360, vw - 24);
  const cardH = cardEl ? cardEl.offsetHeight : 220;
  const pad = 14;

  if (!rect.value) {
    cardPos.value = {
      left: Math.max(pad, Math.round((vw - cardW) / 2)),
      top: Math.max(pad, Math.round((vh - cardH) / 2)),
    };
    return;
  }

  const target = rect.value;
  // Prefer placing below target; if crowded, flip above; otherwise place beside.
  let top = target.top + target.height + pad;
  let left = target.left;
  if (top + cardH > vh - pad) {
    const above = target.top - cardH - pad;
    if (above >= pad) {
      top = above;
    } else if (target.left + target.width + pad + cardW <= vw - pad) {
      left = target.left + target.width + pad;
      top = Math.max(pad, Math.min(target.top, vh - cardH - pad));
    } else if (target.left - cardW - pad >= pad) {
      left = target.left - cardW - pad;
      top = Math.max(pad, Math.min(target.top, vh - cardH - pad));
    } else {
      top = Math.max(pad, vh - cardH - pad);
    }
  }

  left = Math.max(pad, Math.min(left, vw - cardW - pad));
  top = Math.max(pad, Math.min(top, vh - cardH - pad));
  cardPos.value = { left: Math.round(left), top: Math.round(top) };
}

function measureAnchor(scrollIntoView = false): void {
  disconnectObserver();
  if (!guide.tourActive.value || !step.value || guide.tourDegradedReason.value) {
    rect.value = null;
    void nextTick(() => positionCard());
    return;
  }
  const el = findVisibleGuideAnchor(step.value.anchor);
  if (!el) {
    rect.value = null;
    void nextTick(() => positionCard());
    return;
  }
  if (scrollIntoView && typeof el.scrollIntoView === "function") {
    const prefersReduced = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    el.scrollIntoView({ block: "nearest", inline: "nearest", behavior: prefersReduced ? "auto" : "smooth" });
  }
  const box = el.getBoundingClientRect();
  const margin = 5;
  rect.value = {
    top: Math.max(4, Math.round(box.top - margin)),
    left: Math.max(4, Math.round(box.left - margin)),
    width: Math.max(24, Math.round(box.width + margin * 2)),
    height: Math.max(24, Math.round(box.height + margin * 2)),
  };
  if (typeof ResizeObserver !== "undefined") {
    if (!resizeObserver) resizeObserver = new ResizeObserver(() => measureAnchor(false));
    observedEl = el;
    resizeObserver.observe(el);
  }
  void nextTick(() => positionCard());
}

function onViewportChange(): void {
  if (guide.tourActive.value) measureAnchor(false);
}

// Capture-phase Escape so SpotlightTour always exits first before underlying modals
// (e.g. TemporaryRecognitionView's own window keydown Escape handler).
function onKeydownCapture(event: KeyboardEvent): void {
  if (!guide.tourActive.value) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    guide.exitTour(true);
  } else if (event.key === "ArrowRight") {
    event.preventDefault();
    void guide.nextStep();
  } else if (event.key === "ArrowLeft" && !isFirst.value) {
    event.preventDefault();
    void guide.prevStep();
  }
}

watch(
  () => [guide.tourActive.value, guide.tourIndex.value, guide.anchorTick.value] as const,
  async ([active]) => {
    if (!active) {
      disconnectObserver();
      rect.value = null;
      return;
    }
    await nextTick();
    measureAnchor(true);
    cardRef.value?.focus();
  },
  { immediate: true },
);

onMounted(() => {
  window.addEventListener("resize", onViewportChange, { passive: true });
  window.addEventListener("scroll", onViewportChange, { passive: true, capture: true });
  window.addEventListener("keydown", onKeydownCapture, { capture: true });
});

onBeforeUnmount(() => {
  disconnectObserver();
  resizeObserver?.disconnect();
  resizeObserver = null;
  window.removeEventListener("resize", onViewportChange);
  window.removeEventListener("scroll", onViewportChange, { capture: true });
  window.removeEventListener("keydown", onKeydownCapture, { capture: true });
});
</script>

<template>
  <Teleport to="body">
    <div v-if="guide.tourActive.value && step" class="guide-spotlight-layer" aria-live="polite">
      <!-- Non-blocking dimmed mask with cutout around the highlighted real DOM anchor -->
      <svg class="guide-spotlight-svg" aria-hidden="true">
        <defs>
          <mask id="invoicehub-guide-cutout">
            <rect x="0" y="0" width="100%" height="100%" fill="white" />
            <rect
              v-if="rect"
              :x="rect.left"
              :y="rect.top"
              :width="rect.width"
              :height="rect.height"
              rx="8"
              fill="black"
            />
          </mask>
        </defs>
        <rect
          x="0"
          y="0"
          width="100%"
          height="100%"
          fill="rgba(0, 0, 0, 0.34)"
          mask="url(#invoicehub-guide-cutout)"
        />
      </svg>

      <div
        v-if="rect"
        class="guide-spotlight-ring"
        aria-hidden="true"
        :style="{
          top: `${rect.top}px`,
          left: `${rect.left}px`,
          width: `${rect.width}px`,
          height: `${rect.height}px`,
        }"
      />

      <section
        ref="cardRef"
        class="guide-spotlight-card"
        role="dialog"
        aria-modal="false"
        tabindex="-1"
        :aria-label="`实景导览：${step.title}`"
        :style="{ top: `${cardPos.top}px`, left: `${cardPos.left}px` }"
      >
        <div class="guide-spotlight-card__top">
          <span class="guide-spotlight-card__step">
            {{ step.moduleLabel }} · {{ guide.tourIndex.value + 1 }} / {{ stepCount }}
          </span>
          <button
            type="button"
            class="guide-spotlight-card__close"
            aria-label="退出实景导览"
            @click="guide.exitTour(true)"
          >跳过 (Esc)</button>
        </div>

        <h3>{{ step.title }}</h3>
        <p>{{ step.tip }}</p>

        <p v-if="guide.tourDegradedReason.value" class="guide-spotlight-card__note">
          {{ guide.tourDegradedReason.value }}
        </p>

        <GuideDiagram
          v-if="showFallbackDiagram && activeModule"
          :module-id="activeModule.id"
          :hotspots="activeModule.hotspots"
          :active-id="step.diagramHotspotId"
          compact
        />

        <div class="guide-spotlight-card__foot">
          <button
            type="button"
            class="link"
            @click="guide.openAtlas(step.moduleId)"
          >打开全景图谱</button>
          <div class="guide-spotlight-card__nav">
            <button
              v-if="!isFirst"
              type="button"
              class="ghost"
              @click="guide.prevStep()"
            >上一步</button>
            <button
              type="button"
              class="primary"
              @click="guide.nextStep()"
            >{{ isLast ? "完成" : "下一步" }}</button>
          </div>
        </div>
      </section>
    </div>
  </Teleport>
</template>
