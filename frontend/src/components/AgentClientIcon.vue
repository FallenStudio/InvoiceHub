<script setup lang="ts">
import { computed } from "vue";
import type { AgentSource } from "../stores/agents";

// Crisp inline vector icons matching the desktop software visual marks for
// WorkBuddy, ChatGPT/Codex, and Claude Code. Rendered inline so Vite keeps the
// single-bundle static contract (index.html + app.css + app.js) without extra files.
const props = withDefaults(defineProps<{ source: AgentSource | string; size?: number }>(), { size: 28 });

const uid = Math.random().toString(36).slice(2, 8);
const boxStyle = computed(() => ({ width: `${props.size}px`, height: `${props.size}px` }));
</script>

<template>
  <span class="agent-brand-icon" :style="boxStyle" aria-hidden="true">
    <!-- WorkBuddy Desktop: emerald-teal squircle with tilted white cat-ear buddy visor -->
    <svg v-if="source === 'workbuddy'" viewBox="0 0 64 64" fill="none">
      <defs>
        <linearGradient :id="`wb-bg-${uid}`" x1="8" y1="6" x2="58" y2="60" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stop-color="#05D3A8" />
          <stop offset="100%" stop-color="#00B677" />
        </linearGradient>
        <linearGradient :id="`wb-mask-${uid}`" x1="12" y1="16" x2="54" y2="56" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.96" />
          <stop offset="100%" stop-color="#E6FFF7" stop-opacity="0.92" />
        </linearGradient>
        <clipPath :id="`wb-clip-${uid}`">
          <rect x="3" y="3" width="58" height="58" rx="15" />
        </clipPath>
      </defs>
      <g :clip-path="`url(#wb-clip-${uid})`">
        <rect x="3" y="3" width="58" height="58" rx="15" :fill="`url(#wb-bg-${uid})`" />
        <!-- Tilted cat-ear head silhouette -->
        <path
          d="M11 63 L9 46 C7 40 6 35 7.5 32.5 C9 30 16 30.8 22.5 32.5 C26.5 28.5 32 25.5 38 23.5 C40.5 16.2 44.2 10.2 46.8 9.8 C49.4 9.4 53.5 15.8 56.2 22.8 C59.8 24.4 63 26.8 64 29 L64 64 Z"
          :fill="`url(#wb-mask-${uid})`"
        />
        <!-- Inner emerald visor -->
        <g transform="rotate(-24 44 46)">
          <rect x="20" y="31" width="46" height="33" rx="13" :fill="`url(#wb-bg-${uid})`" />
          <rect x="31" y="42" width="7" height="13" rx="3.5" fill="#FFFFFF" />
          <rect x="46" y="42" width="7" height="13" rx="3.5" fill="#FFFFFF" />
        </g>
      </g>
    </svg>

    <!-- ChatGPT / Codex Desktop: periwinkle-indigo 6-lobe flower cloud with crisp white >_ prompt -->
    <svg v-else-if="source === 'codex'" viewBox="0 0 64 64" fill="none">
      <defs>
        <linearGradient :id="`cx-bg-${uid}`" x1="22" y1="8" x2="48" y2="58" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stop-color="#D7B7FF" />
          <stop offset="46%" stop-color="#6082FF" />
          <stop offset="100%" stop-color="#223BFF" />
        </linearGradient>
      </defs>
      <g :fill="`url(#cx-bg-${uid})`">
        <circle cx="28" cy="19" r="13.5" />
        <circle cx="43" cy="23.5" r="13.5" />
        <circle cx="46.5" cy="38.5" r="13.5" />
        <circle cx="35.5" cy="46.5" r="13.5" />
        <circle cx="20.5" cy="42.5" r="13.5" />
        <circle cx="17" cy="27.5" r="13.5" />
        <circle cx="32" cy="33" r="15" />
      </g>
      <path d="M21.5 25.5 L29.5 32.5 L21.5 39.5" stroke="#FFFFFF" stroke-width="5.2" stroke-linecap="round" stroke-linejoin="round" />
      <path d="M33.5 39.5 H44.5" stroke="#FFFFFF" stroke-width="5.2" stroke-linecap="round" />
    </svg>

    <!-- Claude Code / Claude Desktop: Anthropic warm terracotta squircle with 12-ray starburst -->
    <svg v-else-if="source === 'claude'" viewBox="0 0 64 64" fill="none">
      <rect x="3" y="3" width="58" height="58" rx="15" fill="#D97757" />
      <g transform="translate(32 32)" fill="#FFF7F2">
        <rect x="-2.4" y="-19" width="4.8" height="15" rx="2.4" />
        <rect x="-2.4" y="-19" width="4.8" height="15" rx="2.4" transform="rotate(30)" />
        <rect x="-2.4" y="-19" width="4.8" height="15" rx="2.4" transform="rotate(60)" />
        <rect x="-2.4" y="-19" width="4.8" height="15" rx="2.4" transform="rotate(90)" />
        <rect x="-2.4" y="-19" width="4.8" height="15" rx="2.4" transform="rotate(120)" />
        <rect x="-2.4" y="-19" width="4.8" height="15" rx="2.4" transform="rotate(150)" />
        <rect x="-2.4" y="-19" width="4.8" height="15" rx="2.4" transform="rotate(180)" />
        <rect x="-2.4" y="-19" width="4.8" height="15" rx="2.4" transform="rotate(210)" />
        <rect x="-2.4" y="-19" width="4.8" height="15" rx="2.4" transform="rotate(240)" />
        <rect x="-2.4" y="-19" width="4.8" height="15" rx="2.4" transform="rotate(270)" />
        <rect x="-2.4" y="-19" width="4.8" height="15" rx="2.4" transform="rotate(300)" />
        <rect x="-2.4" y="-19" width="4.8" height="15" rx="2.4" transform="rotate(330)" />
        <circle cx="0" cy="0" r="5.5" />
      </g>
    </svg>

    <!-- Fallback neutral badge -->
    <svg v-else viewBox="0 0 64 64" fill="none">
      <rect x="3" y="3" width="58" height="58" rx="15" fill="#686B60" />
      <circle cx="32" cy="32" r="12" fill="#FFFFFF" />
    </svg>
  </span>
</template>
