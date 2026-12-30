<script setup lang="ts">
import { computed } from "vue";
import type { GuideHotspot, GuideModuleId } from "../../guides/guideRegistry";

const props = withDefaults(
  defineProps<{
    moduleId: GuideModuleId;
    hotspots: ReadonlyArray<GuideHotspot>;
    activeId?: string;
    compact?: boolean;
  }>(),
  { activeId: "", compact: false },
);

const emit = defineEmits<{ select: [id: string] }>();

const currentId = computed(() => props.activeId || props.hotspots[0]?.id || "");
const activeSpot = computed(() => props.hotspots.find((h) => h.id === currentId.value) ?? props.hotspots[0] ?? null);

function onPinKeydown(event: KeyboardEvent, index: number): void {
  if (event.key === "ArrowRight" || event.key === "ArrowDown") {
    event.preventDefault();
    const next = props.hotspots[(index + 1) % props.hotspots.length];
    if (next) emit("select", next.id);
  } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
    event.preventDefault();
    const prev = props.hotspots[(index - 1 + props.hotspots.length) % props.hotspots.length];
    if (prev) emit("select", prev.id);
  }
}
</script>

<template>
  <div class="guide-diagram" :class="{ 'guide-diagram--compact': compact }">
    <svg viewBox="0 0 400 220" role="img" :aria-label="`${moduleId} 模块结构示意图`">
      <!-- Outer Swiss-ledger canvas frame -->
      <rect x="4" y="4" width="392" height="212" rx="6" fill="var(--surface)" stroke="var(--line)" stroke-width="1" />

      <!-- 1. Overview schematic: Period bar + 3 face-value ledger figures + 6m rhythm + tax rail + ops split -->
      <g v-if="moduleId === 'overview'">
        <line x1="16" y1="44" x2="384" y2="44" stroke="var(--line)" stroke-width="1" />
        <rect x="18" y="18" width="96" height="16" rx="3" fill="var(--surface-2)" />
        <rect x="210" y="16" width="94" height="20" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <rect x="312" y="16" width="72" height="20" rx="4" fill="var(--accent)" />
        <!-- Left asymmetric ledger trio + rhythm bars -->
        <line x1="256" y1="52" x2="256" y2="144" stroke="var(--line)" stroke-width="1" />
        <rect x="18" y="56" width="72" height="40" rx="4" fill="var(--surface-2)" stroke="var(--accent)" stroke-width="1.2" />
        <rect x="96" y="56" width="72" height="40" rx="4" fill="var(--surface-2)" />
        <rect x="174" y="56" width="72" height="40" rx="4" fill="var(--surface-2)" />
        <!-- Rhythm bars -->
        <rect x="28" y="122" width="10" height="18" rx="1.5" fill="var(--accent)" />
        <rect x="41" y="128" width="10" height="12" rx="1.5" fill="var(--line)" />
        <rect x="66" y="112" width="10" height="28" rx="1.5" fill="var(--accent)" />
        <rect x="79" y="120" width="10" height="20" rx="1.5" fill="var(--line)" />
        <rect x="104" y="106" width="10" height="34" rx="1.5" fill="var(--accent)" />
        <rect x="117" y="118" width="10" height="22" rx="1.5" fill="var(--line)" />
        <rect x="142" y="116" width="10" height="24" rx="1.5" fill="var(--accent)" />
        <rect x="155" y="124" width="10" height="16" rx="1.5" fill="var(--line)" />
        <rect x="180" y="110" width="10" height="30" rx="1.5" fill="var(--accent)" />
        <rect x="193" y="116" width="10" height="24" rx="1.5" fill="var(--line)" />
        <!-- Right tax KV rail -->
        <rect x="268" y="58" width="114" height="14" rx="2" fill="var(--surface-2)" />
        <line x1="268" y1="84" x2="382" y2="84" stroke="var(--line)" />
        <rect x="268" y="92" width="114" height="14" rx="2" fill="var(--surface-2)" />
        <line x1="268" y1="116" x2="382" y2="116" stroke="var(--line)" />
        <rect x="268" y="124" width="114" height="14" rx="2" fill="var(--surface-2)" />
        <!-- Bottom split: priority todos + bank summary -->
        <line x1="16" y1="152" x2="384" y2="152" stroke="var(--line)" stroke-width="1" />
        <line x1="200" y1="158" x2="200" y2="206" stroke="var(--line)" stroke-width="1" />
        <circle cx="28" cy="172" r="3.5" fill="var(--warn)" />
        <rect x="38" y="167" width="146" height="10" rx="2" fill="var(--surface-2)" />
        <circle cx="28" cy="192" r="3.5" fill="var(--ok)" />
        <rect x="38" y="187" width="132" height="10" rx="2" fill="var(--surface-2)" />
        <rect x="212" y="164" width="168" height="38" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
      </g>

      <!-- 2. Data directories schematic: Toolbar + 6 folder rows + single-line actions + ledger bar -->
      <g v-else-if="moduleId === 'data'">
        <rect x="18" y="16" width="66" height="20" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <rect x="92" y="16" width="84" height="20" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <rect x="184" y="16" width="90" height="20" rx="4" fill="var(--accent)" />
        <line x1="16" y1="46" x2="384" y2="46" stroke="var(--line)" />
        <!-- 6 folder rows -->
        <g v-for="row in 5" :key="row">
          <rect :y="52 + (row - 1) * 22" x="18" width="96" height="14" rx="2" fill="var(--surface-2)" />
          <rect :y="52 + (row - 1) * 22" x="124" width="108" height="14" rx="2" fill="var(--surface-2)" opacity="0.7" />
          <rect :y="52 + (row - 1) * 22" x="284" width="48" height="14" rx="3" fill="var(--surface-2)" stroke="var(--line)" />
          <rect :y="52 + (row - 1) * 22" x="338" width="44" height="14" rx="3" fill="var(--surface-2)" stroke="var(--line)" />
          <line :y1="70 + (row - 1) * 22" :y2="70 + (row - 1) * 22" x1="18" x2="382" stroke="var(--line)" opacity="0.6" />
        </g>
        <!-- Bottom ledger summary strip -->
        <rect x="18" y="170" width="364" height="32" rx="4" fill="var(--surface-2)" stroke="var(--accent)" stroke-dasharray="3 2" />
        <rect x="30" y="180" width="110" height="12" rx="2" fill="var(--line)" />
        <rect x="160" y="180" width="84" height="12" rx="2" fill="var(--accent)" opacity="0.65" />
        <rect x="264" y="180" width="104" height="12" rx="2" fill="var(--line)" />
      </g>

      <!-- 3. Business / Cost workbench schematic: 5 tabs + 3-way basis + 6 KPI cards + cart -->
      <g v-else-if="moduleId === 'business'">
        <rect x="18" y="16" width="60" height="20" rx="4" fill="var(--accent)" />
        <rect x="84" y="16" width="60" height="20" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <rect x="150" y="16" width="60" height="20" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <rect x="216" y="16" width="60" height="20" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <rect x="306" y="16" width="76" height="20" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <line x1="16" y1="44" x2="384" y2="44" stroke="var(--line)" />
        <!-- 3-mode basis segmented control -->
        <rect x="18" y="54" width="174" height="22" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <rect x="21" y="57" width="56" height="16" rx="3" fill="var(--accent)" />
        <rect x="204" y="54" width="178" height="22" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <!-- KPI metric cards -->
        <rect x="18" y="88" width="84" height="44" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <rect x="108" y="88" width="84" height="44" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <rect x="198" y="88" width="84" height="44" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <rect x="288" y="88" width="94" height="44" rx="4" fill="var(--surface-2)" stroke="var(--accent)" stroke-width="1.4" />
        <!-- Reference ledger rows + cart indicator -->
        <rect x="18" y="144" width="264" height="58" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <line x1="24" y1="162" x2="276" y2="162" stroke="var(--line)" />
        <line x1="24" y1="182" x2="276" y2="182" stroke="var(--line)" />
        <rect x="292" y="144" width="90" height="58" rx="4" fill="var(--accent)" opacity="0.22" stroke="var(--accent)" />
      </g>

      <!-- 4. Bookkeeping schematic: Period + Export header + split voucher list / debit-credit lines + payroll bar -->
      <g v-else-if="moduleId === 'bookkeeping'">
        <rect x="18" y="16" width="120" height="18" rx="3" fill="var(--surface-2)" />
        <rect x="218" y="16" width="76" height="20" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <rect x="302" y="16" width="80" height="20" rx="4" fill="var(--accent)" />
        <line x1="16" y1="44" x2="384" y2="44" stroke="var(--line)" />
        <!-- Left voucher list -->
        <rect x="18" y="52" width="126" height="114" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <rect x="24" y="60" width="114" height="24" rx="3" fill="var(--accent)" opacity="0.28" stroke="var(--accent)" />
        <rect x="24" y="90" width="114" height="22" rx="3" fill="var(--surface)" stroke="var(--line)" />
        <rect x="24" y="118" width="114" height="22" rx="3" fill="var(--surface)" stroke="var(--line)" />
        <!-- Right debit/credit split editor -->
        <rect x="154" y="52" width="228" height="114" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <line x1="160" y1="74" x2="376" y2="74" stroke="var(--line)" />
        <line x1="160" y1="98" x2="376" y2="98" stroke="var(--line)" />
        <line x1="160" y1="122" x2="376" y2="122" stroke="var(--line)" />
        <line x1="296" y1="58" x2="296" y2="160" stroke="var(--line)" />
        <line x1="336" y1="58" x2="336" y2="160" stroke="var(--line)" />
        <!-- Bottom payroll/tax strip -->
        <rect x="18" y="174" width="364" height="28" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <rect x="28" y="182" width="90" height="12" rx="2" fill="var(--ok)" opacity="0.45" />
        <rect x="130" y="182" width="120" height="12" rx="2" fill="var(--line)" />
      </g>

      <!-- 5. Review schematic: 7-kind monthly matrix + focused detail + consistency -->
      <g v-else-if="moduleId === 'review'">
        <rect x="18" y="18" width="364" height="104" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <line x1="18" y1="42" x2="382" y2="42" stroke="var(--line)" />
        <line x1="18" y1="68" x2="382" y2="68" stroke="var(--line)" />
        <line x1="18" y1="94" x2="382" y2="94" stroke="var(--line)" />
        <rect x="86" y="48" width="44" height="14" rx="3" fill="var(--ok)" opacity="0.35" />
        <rect x="142" y="48" width="44" height="14" rx="3" fill="var(--ok)" opacity="0.35" />
        <rect x="198" y="48" width="44" height="14" rx="3" fill="var(--warn)" opacity="0.45" />
        <rect x="254" y="48" width="44" height="14" rx="3" fill="var(--accent)" />
        <rect x="86" y="74" width="44" height="14" rx="3" fill="var(--ok)" opacity="0.35" />
        <rect x="142" y="74" width="44" height="14" rx="3" fill="var(--warn)" opacity="0.45" />
        <rect x="198" y="74" width="44" height="14" rx="3" fill="var(--ok)" opacity="0.35" />
        <!-- Bottom split: consistency + cross-checks -->
        <rect x="18" y="136" width="176" height="66" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <rect x="206" y="136" width="176" height="66" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
      </g>

      <!-- 6. Home Workbench schematic: Brand hi. + split tasks | draggable 12px splitter | calendar -->
      <g v-else-if="moduleId === 'home'">
        <rect x="16" y="16" width="32" height="28" rx="6" fill="var(--accent)" />
        <rect x="60" y="18" width="224" height="20" rx="4" fill="var(--surface-2)" />
        <rect x="300" y="18" width="82" height="20" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <line x1="16" y1="50" x2="384" y2="50" stroke="var(--line)" />
        <!-- Left tasks -->
        <rect x="18" y="58" width="194" height="146" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <rect x="28" y="68" width="174" height="16" rx="3" fill="var(--warn)" opacity="0.24" />
        <rect x="28" y="94" width="14" height="14" rx="3" fill="var(--surface)" stroke="var(--line)" />
        <rect x="50" y="97" width="142" height="8" rx="2" fill="var(--line)" />
        <rect x="28" y="118" width="14" height="14" rx="3" fill="var(--ok)" opacity="0.55" />
        <line x1="50" y1="125" x2="174" y2="125" stroke="var(--muted)" stroke-width="1.5" />
        <rect x="28" y="142" width="14" height="14" rx="3" fill="var(--surface)" stroke="var(--line)" />
        <rect x="50" y="145" width="128" height="8" rx="2" fill="var(--line)" />
        <!-- Center draggable splitter -->
        <line x1="222" y1="62" x2="222" y2="200" stroke="var(--line)" stroke-width="1" />
        <rect x="220" y="112" width="4" height="32" rx="2" fill="var(--accent)" />
        <!-- Right calendar grid -->
        <rect x="232" y="58" width="150" height="146" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <g v-for="r in 4" :key="r">
          <g v-for="c in 6" :key="c">
            <rect
              :x="240 + (c - 1) * 22"
              :y="74 + (r - 1) * 26"
              width="18"
              height="18"
              rx="3"
              :fill="r === 2 && c === 4 ? 'var(--accent)' : 'var(--surface)'"
              stroke="var(--line)"
            />
          </g>
        </g>
      </g>

      <!-- 7. Temporary recognition schematic: Dropzone -> instant table -> isolated sandbox -->
      <g v-else-if="moduleId === 'temporary'">
        <rect x="18" y="24" width="166" height="172" rx="6" fill="var(--surface-2)" stroke="var(--accent)" stroke-dasharray="5 3" stroke-width="1.4" />
        <rect x="66" y="78" width="70" height="44" rx="4" fill="var(--surface)" stroke="var(--line)" />
        <path d="M192 110h16m-5-5 5 5-5 5" fill="none" stroke="var(--muted)" stroke-width="1.5" />
        <rect x="216" y="24" width="166" height="110" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <line x1="224" y1="52" x2="374" y2="52" stroke="var(--line)" />
        <line x1="224" y1="78" x2="374" y2="78" stroke="var(--line)" />
        <line x1="224" y1="104" x2="374" y2="104" stroke="var(--line)" />
        <rect x="216" y="146" width="166" height="50" rx="4" fill="var(--surface-2)" stroke="var(--ok)" />
      </g>

      <!-- 8. Tools & AI schematic: 4 quadrant capabilities -->
      <g v-else-if="moduleId === 'tools'">
        <rect x="18" y="20" width="174" height="84" rx="5" fill="var(--surface-2)" stroke="var(--accent)" />
        <rect x="208" y="20" width="174" height="84" rx="5" fill="var(--surface-2)" stroke="var(--line)" />
        <rect x="18" y="116" width="174" height="84" rx="5" fill="var(--surface-2)" stroke="var(--line)" />
        <rect x="208" y="116" width="174" height="84" rx="5" fill="var(--surface-2)" stroke="var(--line)" />
        <rect x="30" y="34" width="120" height="12" rx="2" fill="var(--line)" />
        <rect x="30" y="54" width="146" height="12" rx="2" fill="var(--line)" opacity="0.65" />
        <rect x="30" y="74" width="132" height="12" rx="2" fill="var(--line)" opacity="0.65" />
        <rect x="220" y="38" width="96" height="44" rx="4" fill="var(--surface)" stroke="var(--line)" />
        <rect x="30" y="136" width="146" height="46" rx="4" fill="var(--surface)" stroke="var(--line)" />
        <rect x="220" y="136" width="146" height="46" rx="4" fill="var(--surface)" stroke="var(--line)" />
      </g>

      <!-- 9. Settings schematic: Left scoped nav + right appearance/font/runtime -->
      <g v-else>
        <rect x="18" y="18" width="132" height="184" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <rect x="26" y="30" width="116" height="18" rx="3" fill="var(--accent)" opacity="0.28" />
        <rect x="26" y="56" width="116" height="16" rx="3" fill="var(--surface)" />
        <rect x="26" y="80" width="116" height="16" rx="3" fill="var(--surface)" />
        <rect x="26" y="104" width="116" height="16" rx="3" fill="var(--surface)" />
        <rect x="164" y="18" width="218" height="86" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <rect x="176" y="42" width="38" height="24" rx="4" fill="var(--surface)" stroke="var(--accent)" stroke-width="1.5" />
        <rect x="222" y="42" width="38" height="24" rx="4" fill="var(--text)" opacity="0.82" />
        <rect x="268" y="42" width="38" height="24" rx="4" fill="var(--muted)" opacity="0.55" />
        <rect x="314" y="42" width="38" height="24" rx="4" fill="var(--ok)" opacity="0.45" />
        <rect x="164" y="116" width="218" height="86" rx="4" fill="var(--surface-2)" stroke="var(--line)" />
        <circle cx="186" cy="144" r="6" fill="var(--ok)" />
        <rect x="200" y="138" width="130" height="12" rx="2" fill="var(--line)" />
        <rect x="180" y="164" width="184" height="22" rx="4" fill="var(--surface)" stroke="var(--line)" />
      </g>

      <!-- Interactive numbered hotspot pins -->
      <g
        v-for="(spot, index) in hotspots"
        :key="spot.id"
        class="guide-diagram__pin"
        role="button"
        tabindex="0"
        :aria-label="`${index + 1}. ${spot.label}：${spot.tip}`"
        :aria-pressed="currentId === spot.id"
        @click="emit('select', spot.id)"
        @mouseenter="emit('select', spot.id)"
        @keydown.enter.prevent="emit('select', spot.id)"
        @keydown.space.prevent="emit('select', spot.id)"
        @keydown="onPinKeydown($event, index)"
      >
        <circle
          v-if="currentId === spot.id"
          :cx="spot.x"
          :cy="spot.y"
          r="15"
          fill="var(--accent)"
          opacity="0.22"
        />
        <circle
          :cx="spot.x"
          :cy="spot.y"
          r="10.5"
          :fill="currentId === spot.id ? 'var(--accent)' : 'var(--surface)'"
          :stroke="currentId === spot.id ? 'var(--accent)' : 'var(--text)'"
          stroke-width="1.5"
        />
        <text
          :x="spot.x"
          :y="spot.y + 4"
          text-anchor="middle"
          font-size="11"
          font-weight="700"
          :fill="currentId === spot.id ? 'var(--ws-accent-ink, #10111a)' : 'var(--text)'"
        >{{ index + 1 }}</text>
      </g>
    </svg>

    <p v-if="activeSpot && !compact" class="guide-diagram__caption">
      <strong>{{ activeSpot.label }}</strong>
      <span>{{ activeSpot.tip }}</span>
    </p>
  </div>
</template>
