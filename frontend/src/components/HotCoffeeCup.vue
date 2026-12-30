<script lang="ts">
import { ref } from "vue";

export interface HotCupVariant {
  id: "crimson" | "watercolor" | "obsidian";
  src: string;
}

const ASSET_VERSION = "20261227-ws18-3";

export const HOT_CUP_VARIANTS: readonly [HotCupVariant, HotCupVariant, HotCupVariant] = [
  { id: "crimson", src: `/static/sponsor/hot-cup-crimson.webp?v=${ASSET_VERSION}` },
  { id: "watercolor", src: `/static/sponsor/hot-cup-watercolor.webp?v=${ASSET_VERSION}` },
  { id: "obsidian", src: `/static/sponsor/hot-cup-obsidian.webp?v=${ASSET_VERSION}` },
];

const FLIP_HALF_MS = 230;
const FLIP_SETTLE_MS = 340;
const DEFAULT_CYCLE_MS = 7800;

// Shared single-timer flip state so rail and Settings cups stay in sync without duplicate intervals.
const activeIndex = ref(0);
const flipStage = ref<"idle" | "out" | "in">("idle");
let mountedCount = 0;
let pauseHolders = 0;
let cycleTimer: ReturnType<typeof setInterval> | undefined;
let swapTimer: ReturnType<typeof setTimeout> | undefined;
let settleTimer: ReturnType<typeof setTimeout> | undefined;
let preloaded = false;

function prefersReducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return false;
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function preloadCupAssets(): void {
  if (preloaded || typeof window === "undefined" || typeof Image === "undefined") return;
  preloaded = true;
  for (const variant of HOT_CUP_VARIANTS) {
    const img = new Image();
    img.decoding = "async";
    img.src = variant.src;
  }
}

function clearFlipTimers(): void {
  if (swapTimer !== undefined) {
    clearTimeout(swapTimer);
    swapTimer = undefined;
  }
  if (settleTimer !== undefined) {
    clearTimeout(settleTimer);
    settleTimer = undefined;
  }
}

export function triggerCupFlip(): void {
  if (flipStage.value !== "idle") return;
  if (prefersReducedMotion()) return;
  if (pauseHolders > 0) return;
  if (typeof document !== "undefined" && document.hidden) return;

  flipStage.value = "out";
  swapTimer = setTimeout(() => {
    swapTimer = undefined;
    activeIndex.value = (activeIndex.value + 1) % HOT_CUP_VARIANTS.length;
    flipStage.value = "in";
    settleTimer = setTimeout(() => {
      settleTimer = undefined;
      flipStage.value = "idle";
    }, FLIP_SETTLE_MS);
  }, FLIP_HALF_MS);
}

function startCycle(intervalMs: number): void {
  if (cycleTimer !== undefined || prefersReducedMotion()) return;
  cycleTimer = setInterval(triggerCupFlip, intervalMs);
}

function stopCycleIfUnused(): void {
  if (mountedCount > 0) return;
  if (cycleTimer !== undefined) {
    clearInterval(cycleTimer);
    cycleTimer = undefined;
  }
  clearFlipTimers();
  flipStage.value = "idle";
}

export function resetHotCupCycleForTests(): void {
  if (cycleTimer !== undefined) {
    clearInterval(cycleTimer);
    cycleTimer = undefined;
  }
  clearFlipTimers();
  mountedCount = 0;
  pauseHolders = 0;
  activeIndex.value = 0;
  flipStage.value = "idle";
}
</script>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, watch } from "vue";

const props = withDefaults(
  defineProps<{
    size?: "rail" | "button";
    paused?: boolean;
    cycleMs?: number;
  }>(),
  {
    size: "rail",
    paused: false,
    cycleMs: DEFAULT_CYCLE_MS,
  },
);

const failedSrcs = reactive<Record<string, boolean>>({});
let holdingPause = false;

function syncPause(nextPaused: boolean): void {
  if (nextPaused === holdingPause) return;
  holdingPause = nextPaused;
  pauseHolders = Math.max(0, pauseHolders + (nextPaused ? 1 : -1));
}

watch(() => props.paused, (val) => syncPause(Boolean(val)), { immediate: true });

onMounted(() => {
  mountedCount += 1;
  preloadCupAssets();
  startCycle(props.cycleMs);
});

onBeforeUnmount(() => {
  syncPause(false);
  mountedCount = Math.max(0, mountedCount - 1);
  stopCycleIfUnused();
});

const currentVariant = computed<HotCupVariant>(
  () => HOT_CUP_VARIANTS[activeIndex.value] ?? HOT_CUP_VARIANTS[0],
);
</script>

<template>
  <span
    class="hot-cup"
    :class="[`hot-cup--${size}`, `hot-cup--stage-${flipStage}`]"
    :data-cup-variant="currentVariant.id"
    :data-flip-stage="flipStage"
    aria-hidden="true"
  >
    <span class="hot-cup__stage">
      <span class="hot-cup__vessel">
        <img
          v-if="!failedSrcs[currentVariant.src]"
          class="hot-cup__img"
          :src="currentVariant.src"
          alt=""
          width="240"
          height="388"
          decoding="async"
          draggable="false"
          @error="failedSrcs[currentVariant.src] = true"
        />
        <!-- Minimal outline-free fallback silhouette if static asset is absent in custom/degraded builds. -->
        <svg v-else class="hot-cup__fallback" viewBox="0 0 36 58" fill="none">
          <path d="M7 14 L29 14 L25.6 54 Q18 56 10.4 54 Z" fill="#B82931" />
          <path d="M7.6 23 Q18 24.4 28.4 23 L26.9 41 Q18 42.4 9.1 41 Z" fill="#C29564" />
          <path d="M5 10.5 Q5 8.5 7.5 8.5 L28.5 8.5 Q31 8.5 31 10.5 L31 13.2 Q31 14.5 29 14.5 L7 14.5 Q5 14.5 5 13.2 Z" fill="#F2EEE9" />
          <path d="M8 8.8 L10 5 Q11 3.8 13 3.8 L22 3.8 L23 2.2 Q23.6 1.5 25 1.5 L27 1.5 Q28 1.5 28.4 2.5 L29.2 8.8 Z" fill="#FAF7F2" />
        </svg>
      </span>
    </span>

    <span class="hot-cup__shadow" />
  </span>
</template>
