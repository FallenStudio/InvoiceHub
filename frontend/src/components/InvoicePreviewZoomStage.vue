<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { vTooltip } from "../tooltip";

const props = withDefaults(
  defineProps<{
    src: string;
    alt: string;
    imgClass?: string;
    resetKey?: string | number;
    modelValue?: number;
    minScale?: number;
    maxScale?: number;
    step?: number;
  }>(),
  {
    imgClass: "source-preview__page",
    minScale: 0.5,
    maxScale: 3.0,
    step: 0.15,
  },
);

const emit = defineEmits<{
  error: [];
  "update:modelValue": [scale: number];
}>();

const viewport = ref<HTMLElement | null>(null);
const imageEl = ref<HTMLImageElement | null>(null);
const scale = ref(clampScale(props.modelValue ?? 1));
const natural = ref({ width: 0, height: 0 });
const box = ref({ width: 0, height: 0 });
const dragging = ref(false);

let resizeObserver: ResizeObserver | null = null;
let dragState: { x: number; y: number; left: number; top: number } | null = null;

function clampScale(value: number): number {
  const safe = Number.isFinite(value) ? value : 1;
  return Math.round(Math.min(props.maxScale, Math.max(props.minScale, safe)) * 100) / 100;
}

const percentText = computed(() => `${Math.round(scale.value * 100)}%`);
const canZoomOut = computed(() => scale.value > props.minScale + 0.001);
const canZoomIn = computed(() => scale.value < props.maxScale - 0.001);
const canPan = computed(() => scale.value > 1.001);

function syncViewportBox(): void {
  const el = viewport.value;
  if (!el) return;
  box.value = {
    width: Math.max(0, el.clientWidth - 24),
    height: Math.max(0, el.clientHeight - 24),
  };
}

const imgStyle = computed<Record<string, string>>(() => {
  const nw = natural.value.width;
  const nh = natural.value.height;
  const vw = box.value.width;
  const vh = box.value.height;
  if (nw > 0 && nh > 0 && vw > 0 && vh > 0) {
    const fitRatio = Math.min(vw / nw, vh / nh);
    const width = Math.max(1, Math.round(nw * fitRatio * scale.value));
    const height = Math.max(1, Math.round(nh * fitRatio * scale.value));
    return { width: `${width}px`, height: `${height}px`, maxWidth: "none", maxHeight: "none" };
  }
  if (vw <= 0) {
    return { width: `${Math.round(scale.value * 100)}%`, height: "auto" };
  }
  const style: Record<string, string> = {
    width: `${Math.max(1, Math.round(vw * scale.value))}px`,
    height: "auto",
    maxWidth: "none",
  };
  if (scale.value <= 1) {
    style.maxHeight = `${Math.max(1, vh)}px`;
  } else {
    style.maxHeight = "none";
  }
  return style;
});

async function applyScale(next: number): Promise<void> {
  const target = clampScale(next);
  if (Math.abs(target - scale.value) < 0.001) return;
  const el = viewport.value;
  // Preserve viewport center ratio before resizing so zooming stays balanced around center.
  const ratioX = el && el.scrollWidth > el.clientWidth && el.clientWidth > 0
    ? (el.scrollLeft + el.clientWidth / 2) / el.scrollWidth
    : 0.5;
  const ratioY = el && el.scrollHeight > el.clientHeight && el.clientHeight > 0
    ? (el.scrollTop + el.clientHeight / 2) / el.scrollHeight
    : 0.5;
  scale.value = target;
  emit("update:modelValue", target);
  await nextTick();
  if (!el || el.clientWidth <= 0) return;
  el.scrollLeft = Math.max(0, ratioX * el.scrollWidth - el.clientWidth / 2);
  el.scrollTop = Math.max(0, ratioY * el.scrollHeight - el.clientHeight / 2);
}

function zoomIn(): void {
  void applyScale(scale.value + props.step);
}

function zoomOut(): void {
  void applyScale(scale.value - props.step);
}

function resetZoom(): void {
  void applyScale(1);
}

function onWheel(event: WheelEvent): void {
  if (!event.deltaY) return;
  const delta = event.deltaY < 0 ? props.step : -props.step;
  void applyScale(scale.value + delta);
}

function onDblClick(): void {
  void applyScale(scale.value > 1.1 ? 1 : 1.75);
}

function onLoad(): void {
  syncViewportBox();
  const el = imageEl.value;
  if (!el) return;
  natural.value = { width: el.naturalWidth || 0, height: el.naturalHeight || 0 };
}

function onPointerDown(event: PointerEvent): void {
  if (event.button !== 0 || !canPan.value || !viewport.value) return;
  dragState = {
    x: event.clientX,
    y: event.clientY,
    left: viewport.value.scrollLeft,
    top: viewport.value.scrollTop,
  };
  dragging.value = true;
}

function onPointerMove(event: PointerEvent): void {
  if (!dragState || !viewport.value) return;
  viewport.value.scrollLeft = dragState.left - (event.clientX - dragState.x);
  viewport.value.scrollTop = dragState.top - (event.clientY - dragState.y);
}

function endDrag(): void {
  dragState = null;
  dragging.value = false;
}

watch(
  () => [props.src, props.resetKey],
  () => {
    natural.value = { width: 0, height: 0 };
    scale.value = 1;
    emit("update:modelValue", 1);
    if (viewport.value) {
      viewport.value.scrollLeft = 0;
      viewport.value.scrollTop = 0;
    }
  },
);

watch(
  () => props.modelValue,
  (next) => {
    if (typeof next === "number" && Math.abs(clampScale(next) - scale.value) >= 0.001) {
      void applyScale(next);
    }
  },
);

onMounted(() => {
  syncViewportBox();
  if (typeof ResizeObserver !== "undefined" && viewport.value) {
    resizeObserver = new ResizeObserver(syncViewportBox);
    resizeObserver.observe(viewport.value);
  }
  window.addEventListener("pointermove", onPointerMove);
  window.addEventListener("pointerup", endDrag);
  window.addEventListener("pointercancel", endDrag);
});

onBeforeUnmount(() => {
  resizeObserver?.disconnect();
  resizeObserver = null;
  window.removeEventListener("pointermove", onPointerMove);
  window.removeEventListener("pointerup", endDrag);
  window.removeEventListener("pointercancel", endDrag);
});
</script>

<template>
  <div class="preview-zoom" :data-scale="scale.toFixed(2)">
    <div class="preview-zoom__bar" role="toolbar" aria-label="发票预览缩放控制">
      <button type="button" class="preview-zoom__btn" v-tooltip="'缩小（滚轮向下）'" aria-label="缩小" :disabled="!canZoomOut" @click="zoomOut">−</button>
      <button type="button" class="preview-zoom__pct" v-tooltip="'重置为 100% 大小'" aria-label="重置缩放" @click="resetZoom">{{ percentText }}</button>
      <button type="button" class="preview-zoom__btn" v-tooltip="'放大（滚轮向上）'" aria-label="放大" :disabled="!canZoomIn" @click="zoomIn">+</button>
      <button type="button" class="preview-zoom__fit" v-tooltip="'适应窗口尺寸'" aria-label="适应窗口" :disabled="Math.abs(scale - 1) < 0.001" @click="resetZoom">适应</button>
    </div>
    <div
      ref="viewport"
      class="preview-zoom__viewport"
      :class="{ 'is-pannable': canPan, 'is-dragging': dragging }"
      @wheel.prevent="onWheel"
      @dblclick="onDblClick"
      @pointerdown="onPointerDown"
    >
      <div class="preview-zoom__canvas">
        <img
          ref="imageEl"
          :class="imgClass"
          :src="src"
          :alt="alt"
          :style="imgStyle"
          draggable="false"
          @load="onLoad"
          @error="emit('error')"
        >
      </div>
    </div>
  </div>
</template>
