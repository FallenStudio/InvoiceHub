<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { vTooltip } from "../tooltip";

const props = withDefaults(
  defineProps<{
    src: string;
    layerUrl?: string;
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

interface Layer {
  width: number; height: number; rotation: number;
  words: [number, number, number, number, string][];
}
const layer = ref<Layer>();
const layerMessage = ref("");
const selecting = ref(true);
const layerBox = computed(() => {
  const { width:w, height:h, rotation:r } = layer.value!;
  return {
    view: r % 180 ? `0 0 ${h} ${w}` : `0 0 ${w} ${h}`,
    transform: `translate(${r === 90 ? h : r === 180 ? w : 0},${r === 270 ? w : r === 180 ? h : 0}) rotate(${r})`,
  };
});
watch(() => props.layerUrl, async (url, _, cleanup) => {
  layer.value = undefined;
  layerMessage.value = "";
  if (!url) return;
  const controller = new AbortController();
  cleanup(() => controller.abort());
  try {
    const res = await fetch(url, { signal: controller.signal, cache: "no-store" });
    if (!res.ok) throw Error();
    const next: Layer = await res.json();
    if (controller.signal.aborted) return;
    if (next.words.length) layer.value = next;
    else layerMessage.value = "本页无可选文字";
  } catch {
    if (!controller.signal.aborted) layerMessage.value = "文字读取失败";
  }
}, { immediate:true });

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
      <button v-if="layer" type="button" :aria-pressed="selecting" @click="selecting = !selecting"
        v-tooltip="'选字时可拖选复制，关闭后可拖动票面'">{{ selecting ? '选字复制 ✓' : '选字复制' }}</button>
      <small v-else-if="layerMessage">{{ layerMessage }}</small>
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
        <div class="ticket-page">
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
        <svg v-if="layer && selecting && natural.width" class="ticket-text" :viewBox="layerBox.view" preserveAspectRatio="none">
          <g :transform="layerBox.transform">
            <text v-for="([x,y,right,bottom,word], i) in layer.words" :key="i"
              :x="x" :y="bottom - (bottom-y)*0.18" :font-size="(bottom-y)*0.86"
              :textLength="right-x" lengthAdjust="spacingAndGlyphs"
              @pointerdown.stop @dblclick.stop>{{ word }}</text>
          </g>
        </svg>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.preview-zoom__bar { flex-wrap:wrap; }
.ticket-page { position:relative; flex:none; }
.ticket-text { position:absolute; inset:0; width:100%; height:100%; pointer-events:none; }
.ticket-text text { fill:transparent; cursor:text; pointer-events:all; -webkit-user-select:text; user-select:text; }
.ticket-text text::selection { background:rgba(45,125,230,.32); color:transparent; }
</style>
