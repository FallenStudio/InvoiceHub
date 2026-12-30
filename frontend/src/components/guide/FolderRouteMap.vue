<script setup lang="ts">
import { computed } from "vue";
import type { Company, FolderRole } from "../../api/types";
import { buildLiveFolderRoutes } from "../../guides/guideContext";

const props = defineProps<{ company?: Company | null }>();
const emit = defineEmits<{ openFolder: [key: FolderRole] }>();

const routes = computed(() => buildLiveFolderRoutes(props.company));
</script>

<template>
  <section class="guide-extra" aria-label="六类资料去向速查">
    <header class="guide-extra__head">
      <h4>手里的文件放哪里？一眼对照 6 类目录</h4>
      <span>{{ company ? `实时对应「${company.name}」已保存映射，不触发扫盘` : "尚未选择公司，展示标准 6 类目录结构" }}</span>
    </header>
    <div class="folder-route-grid">
      <article v-for="item in routes" :key="item.key" class="folder-route-card">
        <div class="folder-route-card__top">
          <strong>{{ item.label }}</strong>
          <span class="folder-route-card__status" :class="`folder-route-card__status--${item.statusTone}`">
            {{ item.statusText }}
          </span>
        </div>
        <p class="folder-route-card__file">{{ item.file }}</p>
        <div class="folder-route-card__path">
          <span>{{ item.formats }}</span>
          <template v-if="item.pathDisplay && item.pathDisplay !== item.label">
            <span> · {{ item.pathDisplay }}</span>
          </template>
        </div>
        <div class="folder-route-card__foot">
          <span>→ {{ item.resultShort }}</span>
          <button
            v-if="item.canOpen"
            type="button"
            class="link"
            @click="emit('openFolder', item.key)"
          >打开 →</button>
        </div>
      </article>
    </div>
  </section>
</template>
