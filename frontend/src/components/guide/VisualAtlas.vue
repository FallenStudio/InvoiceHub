<script setup lang="ts">
import { computed, ref, watch } from "vue";
import type { Company, FolderRole } from "../../api/types";
import {
  GUIDE_MODULE_MAP,
  PIPELINE_CORE_IDS,
  PIPELINE_SUPPORT_IDS,
  type GuideModuleId,
} from "../../guides/guideRegistry";
import { useGuideTour } from "../../composables/useGuideTour";
import WsModal from "../WsModal.vue";
import GuideDiagram from "./GuideDiagram.vue";
import FolderRouteMap from "./FolderRouteMap.vue";
import LedgerFormula from "./LedgerFormula.vue";

const props = defineProps<{
  open: boolean;
  company?: Company | null;
}>();

const emit = defineEmits<{
  close: [];
  navigate: [path: string, section?: "overview" | "directories"];
  openFolder: [key: FolderRole];
}>();

const guide = useGuideTour();
const activeHotspotId = ref("");

const currentModule = computed(() => GUIDE_MODULE_MAP[guide.atlasModuleId.value] ?? GUIDE_MODULE_MAP.overview);
const coreModules = computed(() => PIPELINE_CORE_IDS.map((id) => GUIDE_MODULE_MAP[id]));
const supportModules = computed(() => PIPELINE_SUPPORT_IDS.map((id) => GUIDE_MODULE_MAP[id]));

watch(
  () => [props.open, guide.atlasModuleId.value] as const,
  ([isOpen]) => {
    if (!isOpen) return;
    activeHotspotId.value = currentModule.value.hotspots[0]?.id ?? "";
  },
  { immediate: true },
);

function selectModule(id: GuideModuleId): void {
  guide.atlasModuleId.value = id;
  activeHotspotId.value = GUIDE_MODULE_MAP[id].hotspots[0]?.id ?? "";
}

function goModule(): void {
  const mod = currentModule.value;
  guide.markModuleVisited(mod.id);
  guide.closeAtlas(false);
  emit("navigate", mod.routePath, mod.companySection);
}

function handleOpenFolder(key: FolderRole): void {
  guide.markModuleVisited("data");
  guide.closeAtlas(false);
  emit("openFolder", key);
}

function startModuleSpotlight(): void {
  void guide.startModuleTour(currentModule.value.id);
}

function startCoreSpotlight(): void {
  void guide.startCoreTour();
}
</script>

<template>
  <WsModal
    v-if="open"
    class="guide-atlas-modal"
    :open="open"
    wide
    title="全系统功能导览"
    subtitle="按业务流一图看懂各模块职责；随时按 ? 打开，Esc 退出，不改动任何数据。"
    @close="emit('close')"
  >
    <div class="guide-atlas">
      <div class="guide-atlas__top">
        <p class="guide-atlas__lead">
          日常最常用 <strong>资料 → 总览 → 经营 → 做账</strong> 四步闭环；点击下方任意节点看交互图解，或直接开启实景高亮导览。
        </p>
        <button type="button" class="guide-atlas__core-cta" @click="startCoreSpotlight">
          实景走一遍核心 4 模块 →
        </button>
      </div>

      <!-- Interactive System Workflow Blueprint -->
      <nav class="guide-blueprint" aria-label="系统功能地图">
        <div class="guide-blueprint__row" role="tablist" aria-label="主业务流模块">
          <span class="guide-blueprint__label">核心闭环</span>
          <template v-for="(mod, idx) in coreModules" :key="mod.id">
            <button
              type="button"
              role="tab"
              class="guide-node"
              :class="{ 'is-active': currentModule.id === mod.id }"
              :aria-selected="currentModule.id === mod.id"
              @click="selectModule(mod.id)"
            >
              <span v-if="mod.dailyPrimary" class="guide-node__dot" aria-hidden="true" />
              <span>{{ mod.shortLabel }}</span>
            </button>
            <span v-if="idx < coreModules.length - 1" class="guide-arrow" aria-hidden="true">→</span>
          </template>
        </div>

        <div class="guide-blueprint__row guide-blueprint__row--support" role="tablist" aria-label="日常工作台与工具">
          <span class="guide-blueprint__label">工作台与工具</span>
          <button
            v-for="mod in supportModules"
            :key="mod.id"
            type="button"
            role="tab"
            class="guide-node guide-node--support"
            :class="{ 'is-active': currentModule.id === mod.id }"
            :aria-selected="currentModule.id === mod.id"
            @click="selectModule(mod.id)"
          >{{ mod.shortLabel }}</button>
        </div>
      </nav>

      <!-- Active Module Interactive Stage -->
      <div class="guide-stage" role="tabpanel" :aria-label="currentModule.label">
        <div class="guide-stage__visual">
          <GuideDiagram
            :module-id="currentModule.id"
            :hotspots="currentModule.hotspots"
            :active-id="activeHotspotId"
            @select="activeHotspotId = $event"
          />
          <p class="guide-stage__subitems">
            包含：{{ currentModule.subItems.join(" · ") }}
          </p>
        </div>

        <div class="guide-stage__meta">
          <header class="guide-stage__head">
            <h3>{{ currentModule.label }}</h3>
            <p class="guide-stage__tagline">{{ currentModule.tagline }}</p>
          </header>

          <div class="guide-flow-strip" aria-label="三步流向">
            <div class="guide-flow-step">
              <span class="guide-flow-step__role">输入</span>
              <span class="guide-flow-step__val">{{ currentModule.flow[0] }}</span>
            </div>
            <div class="guide-flow-step">
              <span class="guide-flow-step__role">操作</span>
              <span class="guide-flow-step__val">{{ currentModule.flow[1] }}</span>
            </div>
            <div class="guide-flow-step">
              <span class="guide-flow-step__role">去哪看</span>
              <span class="guide-flow-step__val">{{ currentModule.flow[2] }}</span>
            </div>
          </div>

          <ol class="guide-hotspots" aria-label="界面要点">
            <li v-for="(spot, index) in currentModule.hotspots" :key="spot.id">
              <button
                type="button"
                class="guide-hotspot-btn"
                :class="{ 'is-active': activeHotspotId === spot.id }"
                @click="activeHotspotId = spot.id"
                @mouseenter="activeHotspotId = spot.id"
              >
                <span class="guide-hotspot-btn__num">{{ index + 1 }}</span>
                <span class="guide-hotspot-btn__text">
                  <strong>{{ spot.label }}</strong>
                  <span>{{ spot.tip }}</span>
                </span>
              </button>
            </li>
          </ol>

          <div class="guide-stage__actions">
            <button type="button" class="primary" @click="startModuleSpotlight">
              实景看「{{ currentModule.shortLabel }}」
            </button>
            <button type="button" class="ghost" @click="goModule">
              前往{{ currentModule.shortLabel }} →
            </button>
          </div>
        </div>
      </div>

      <!-- Contextual Visual Extras (zero scrolling text walls) -->
      <FolderRouteMap v-if="currentModule.id === 'data'" :company="company" @open-folder="handleOpenFolder" />
      <LedgerFormula v-else-if="currentModule.id === 'overview'" />
    </div>
  </WsModal>
</template>
